"""Transactional procurement services: SoD, state machines, shortages, and receipts."""
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import uuid

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpRequest
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.renderers import JSONRenderer

from apps.audit.services import record_audit_event
from apps.finance.services import post_goods_receipt_journal
from apps.inventory.selectors import list_products, list_stock_balances, list_warehouses
from apps.inventory.services import record_stock_receipt
from apps.procurement.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    PurchaseRequisitionStatus,
    Supplier,
)
from apps.procurement.selectors import list_suppliers
from apps.procurement.serializers import GoodsReceiptSerializer

MONEY_QUANTUM = Decimal("0.01")
COST_QUANTUM = Decimal("0.0001")

ALLOWED_REQUISITION_TRANSITIONS: dict[str, set[str]] = {
    PurchaseRequisitionStatus.DRAFT: {PurchaseRequisitionStatus.SUBMITTED},
    PurchaseRequisitionStatus.SUBMITTED: {
        PurchaseRequisitionStatus.APPROVED,
        PurchaseRequisitionStatus.REJECTED,
    },
    PurchaseRequisitionStatus.APPROVED: {PurchaseRequisitionStatus.CONVERTED},
    PurchaseRequisitionStatus.REJECTED: set(),
    PurchaseRequisitionStatus.CONVERTED: set(),
}

ALLOWED_PO_TRANSITIONS: dict[str, set[str]] = {
    PurchaseOrderStatus.DRAFT: {PurchaseOrderStatus.ISSUED, PurchaseOrderStatus.CANCELLED},
    PurchaseOrderStatus.ISSUED: {
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
        PurchaseOrderStatus.RECEIVED,
        PurchaseOrderStatus.CANCELLED,
    },
    PurchaseOrderStatus.PARTIALLY_RECEIVED: {
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
        PurchaseOrderStatus.RECEIVED,
    },
    PurchaseOrderStatus.RECEIVED: set(),
    PurchaseOrderStatus.CANCELLED: set(),
}


class SeparationOfDutiesError(APIException):
    """Raised when a creator attempts to approve/reject/issue their own document."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Separation of duties violation: creator cannot approve or issue own record."
    default_code = "separation_of_duties_violation"


class InvalidProcurementTransitionError(APIException):
    """Raised on invalid requisition or PO state transitions."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Invalid procurement state transition."
    default_code = "invalid_procurement_transition"


class OverReceiptError(APIException):
    """Raised when attempting to receive more than ordered on a PO line."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Received quantity exceeds remaining ordered quantity."
    default_code = "over_receipt_not_allowed"


class DuplicateReceiptError(APIException):
    """Raised when a receipt number or idempotency key conflicts."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Duplicate goods receipt or conflicting Idempotency-Key."
    default_code = "duplicate_receipt"


class InvalidProcurementOperationError(APIException):
    """Raised on invalid procurement input."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid procurement operation."
    default_code = "invalid_procurement_operation"


def _validate_req_transition(*, current_status: str, target_status: str) -> None:
    if target_status not in ALLOWED_REQUISITION_TRANSITIONS.get(current_status, set()):
        raise InvalidProcurementTransitionError(
            f"Cannot transition requisition from '{current_status}' to '{target_status}'."
        )


def _validate_po_transition(*, current_status: str, target_status: str) -> None:
    if target_status not in ALLOWED_PO_TRANSITIONS.get(current_status, set()):
        raise InvalidProcurementTransitionError(
            f"Cannot transition purchase order from '{current_status}' to '{target_status}'."
        )


def _build_number(prefix: str) -> str:
    return f"{prefix}-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def _compute_receipt_hash(
    *,
    purchase_order_id,
    receipt_number: str,
    notes: str,
    lines: list[dict],
) -> str:
    canonical = {
        "purchase_order_id": str(purchase_order_id),
        "receipt_number": receipt_number,
        "notes": notes.strip(),
        "lines": sorted(
            [
                {
                    "po_line_id": str(item["po_line_id"]),
                    "quantity_received": format(
                        Decimal(item["quantity_received"]).quantize(COST_QUANTUM), "f"
                    ),
                }
                for item in lines
            ],
            key=lambda x: x["po_line_id"],
        ),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def create_supplier(
    *,
    actor,
    code: str,
    name: str,
    email: str = "",
    phone: str = "",
    payment_terms_days: int = 30,
    request: HttpRequest | None = None,
) -> Supplier:
    """Create a supplier inside the actor's company scope and audit it."""
    with transaction.atomic():
        supplier = Supplier.objects.create(
            company_code=actor.company_code,
            code=code.strip().upper(),
            name=name.strip(),
            email=email.strip().lower(),
            phone=phone.strip(),
            payment_terms_days=payment_terms_days,
            created_by=actor,
        )
        record_audit_event(
            action="procurement.supplier_created",
            target_type="procurement.Supplier",
            target_id=str(supplier.id),
            actor=actor,
            after_values={"code": supplier.code, "name": supplier.name},
            request=request,
            company_code=actor.company_code,
        )
        return supplier


def update_supplier(
    *,
    actor,
    supplier: Supplier,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    payment_terms_days: int | None = None,
    is_active: bool | None = None,
    request: HttpRequest | None = None,
) -> Supplier:
    """Update supplier details inside a transaction with audit logging."""
    with transaction.atomic():
        locked = Supplier.objects.select_for_update().get(pk=supplier.pk)
        before = {"name": locked.name, "is_active": locked.is_active}
        changed = []
        if name is not None and name.strip() != locked.name:
            locked.name = name.strip()
            changed.append("name")
        if email is not None and email.strip().lower() != locked.email:
            locked.email = email.strip().lower()
            changed.append("email")
        if phone is not None and phone.strip() != locked.phone:
            locked.phone = phone.strip()
            changed.append("phone")
        if payment_terms_days is not None and payment_terms_days != locked.payment_terms_days:
            locked.payment_terms_days = payment_terms_days
            changed.append("payment_terms_days")
        if is_active is not None and is_active != locked.is_active:
            locked.is_active = is_active
            changed.append("is_active")

        if changed:
            changed.append("updated_at")
            locked.save(update_fields=changed)
            record_audit_event(
                action="procurement.supplier_updated",
                target_type="procurement.Supplier",
                target_id=str(locked.id),
                actor=actor,
                before_values=before,
                after_values={"name": locked.name, "is_active": locked.is_active},
                request=request,
                company_code=actor.company_code,
            )
        return locked


def create_purchase_requisition(
    *,
    actor,
    warehouse_id,
    reason: str,
    lines: list[dict],
    notes: str = "",
    source_reference_type: str = "",
    source_reference_id: str = "",
    request: HttpRequest | None = None,
) -> PurchaseRequisition:
    """Create a DRAFT purchase requisition."""
    if not lines:
        raise InvalidProcurementOperationError("At least one requisition line is required.")

    with transaction.atomic():
        warehouse = list_warehouses(company_code=actor.company_code).filter(pk=warehouse_id).first()
        if warehouse is None or not warehouse.is_active:
            raise InvalidProcurementOperationError("Active warehouse not found in company scope.")

        product_ids = [item["product_id"] for item in lines]
        products_by_id = {
            p.id: p
            for p in list_products(company_code=actor.company_code).filter(
                id__in=product_ids, is_active=True
            )
        }
        if len(products_by_id) != len(product_ids):
            raise InvalidProcurementOperationError("One or more active products were not found.")

        req = PurchaseRequisition.objects.create(
            company_code=actor.company_code,
            requisition_number=_build_number("PR"),
            warehouse=warehouse,
            status=PurchaseRequisitionStatus.DRAFT,
            reason=reason.strip(),
            notes=notes.strip(),
            source_reference_type=source_reference_type,
            source_reference_id=str(source_reference_id),
            requested_by=actor,
        )

        req_lines = [
            PurchaseRequisitionLine(
                requisition=req,
                product=products_by_id[item["product_id"]],
                quantity=Decimal(item["quantity"]),
                estimated_unit_cost=products_by_id[item["product_id"]].unit_cost.quantize(
                    COST_QUANTUM, rounding=ROUND_HALF_UP
                ),
            )
            for item in lines
        ]
        PurchaseRequisitionLine.objects.bulk_create(req_lines)

        record_audit_event(
            action="procurement.requisition_created",
            target_type="procurement.PurchaseRequisition",
            target_id=str(req.id),
            actor=actor,
            after_values={
                "requisition_number": req.requisition_number,
                "status": req.status,
                "line_count": len(req_lines),
            },
            request=request,
            company_code=actor.company_code,
        )
        return req


def propose_requisition_for_shortage(
    *,
    actor,
    warehouse_id,
    requirements: list[dict],
    reason: str,
    source_reference_type: str = "",
    source_reference_id: str = "",
    auto_create_draft: bool = True,
    request: HttpRequest | None = None,
) -> tuple[list[dict], PurchaseRequisition | None]:
    """Compute shortages (needed minus available) and optionally create a draft requisition."""
    warehouse = list_warehouses(company_code=actor.company_code).filter(pk=warehouse_id).first()
    if warehouse is None or not warehouse.is_active:
        raise InvalidProcurementOperationError("Active warehouse not found in company scope.")

    product_ids = [item["product_id"] for item in requirements]
    products_by_id = {
        p.id: p
        for p in list_products(company_code=actor.company_code).filter(
            id__in=product_ids, is_active=True
        )
    }
    if len(products_by_id) != len(set(product_ids)):
        raise InvalidProcurementOperationError("One or more active products were not found.")

    balances_by_product = {
        bal.product_id: bal.quantity_available
        for bal in list_stock_balances(
            company_code=actor.company_code,
            warehouse_id=warehouse.id,
        ).filter(product_id__in=product_ids)
    }

    # Aggregate needed quantities in case caller passes repeated products.
    aggregated_needed: dict = {}
    for item in requirements:
        pid = item["product_id"]
        aggregated_needed[pid] = aggregated_needed.get(pid, Decimal("0.0000")) + Decimal(
            item["needed_quantity"]
        )

    shortages: list[dict] = []
    req_lines: list[dict] = []
    for pid, needed_qty in aggregated_needed.items():
        available_qty = balances_by_product.get(pid, Decimal("0.0000"))
        shortage_qty = needed_qty - available_qty
        if shortage_qty > Decimal("0.0000"):
            product = products_by_id[pid]
            shortages.append(
                {
                    "product_id": str(pid),
                    "sku": product.sku,
                    "needed_quantity": str(needed_qty),
                    "available_quantity": str(available_qty),
                    "shortage_quantity": str(shortage_qty),
                    "estimated_unit_cost": str(product.unit_cost),
                }
            )
            req_lines.append({"product_id": pid, "quantity": shortage_qty})

    requisition = None
    if auto_create_draft and req_lines:
        requisition = create_purchase_requisition(
            actor=actor,
            warehouse_id=warehouse.id,
            reason=reason,
            lines=req_lines,
            source_reference_type=source_reference_type,
            source_reference_id=source_reference_id,
            request=request,
        )
    return shortages, requisition


def submit_requisition(
    *,
    actor,
    requisition: PurchaseRequisition,
    request: HttpRequest | None = None,
) -> PurchaseRequisition:
    """Submit a DRAFT requisition for approval."""
    with transaction.atomic():
        locked = PurchaseRequisition.objects.select_for_update().get(pk=requisition.pk)
        _validate_req_transition(
            current_status=locked.status,
            target_status=PurchaseRequisitionStatus.SUBMITTED,
        )
        before_status = locked.status
        locked.status = PurchaseRequisitionStatus.SUBMITTED
        locked.submitted_at = timezone.now()
        locked.save(update_fields=["status", "submitted_at", "updated_at"])

        record_audit_event(
            action="procurement.requisition_submitted",
            target_type="procurement.PurchaseRequisition",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "requisition_number": locked.requisition_number,
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked


def approve_requisition(
    *,
    actor,
    requisition: PurchaseRequisition,
    request: HttpRequest | None = None,
) -> PurchaseRequisition:
    """Approve a SUBMITTED requisition, enforcing separation of duties and row locking."""
    with transaction.atomic():
        locked = PurchaseRequisition.objects.select_for_update().get(pk=requisition.pk)
        if actor.id == locked.requested_by_id:
            raise SeparationOfDutiesError(
                "Requisition requester cannot approve their own requisition."
            )
        _validate_req_transition(
            current_status=locked.status,
            target_status=PurchaseRequisitionStatus.APPROVED,
        )

        before_status = locked.status
        locked.status = PurchaseRequisitionStatus.APPROVED
        locked.reviewed_by = actor
        locked.reviewed_at = timezone.now()
        locked.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])

        record_audit_event(
            action="procurement.requisition_approved",
            target_type="procurement.PurchaseRequisition",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "requisition_number": locked.requisition_number,
                "reviewed_by": actor.username,
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked


def reject_requisition(
    *,
    actor,
    requisition: PurchaseRequisition,
    reason: str,
    request: HttpRequest | None = None,
) -> PurchaseRequisition:
    """Reject a SUBMITTED requisition, enforcing separation of duties."""
    with transaction.atomic():
        locked = PurchaseRequisition.objects.select_for_update().get(pk=requisition.pk)
        if actor.id == locked.requested_by_id:
            raise SeparationOfDutiesError(
                "Requisition requester cannot reject their own requisition."
            )
        _validate_req_transition(
            current_status=locked.status,
            target_status=PurchaseRequisitionStatus.REJECTED,
        )

        before_status = locked.status
        locked.status = PurchaseRequisitionStatus.REJECTED
        locked.reviewed_by = actor
        locked.reviewed_at = timezone.now()
        locked.rejection_reason = reason.strip()
        locked.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "rejection_reason",
                "updated_at",
            ]
        )

        record_audit_event(
            action="procurement.requisition_rejected",
            target_type="procurement.PurchaseRequisition",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "requisition_number": locked.requisition_number,
                "rejection_reason": locked.rejection_reason,
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked


def _create_po_internal(
    *,
    actor,
    supplier: Supplier,
    warehouse,
    lines: list[dict],
    requisition: PurchaseRequisition | None = None,
    notes: str = "",
    request: HttpRequest | None = None,
) -> PurchaseOrder:
    product_ids = [item["product_id"] for item in lines]
    products_by_id = {
        p.id: p
        for p in list_products(company_code=actor.company_code).filter(
            id__in=product_ids, is_active=True
        )
    }
    if len(products_by_id) != len(product_ids):
        raise InvalidProcurementOperationError("One or more active products were not found.")

    po_currency = getattr(settings, "ERP_BASE_CURRENCY", "USD")
    po = PurchaseOrder.objects.create(
        company_code=actor.company_code,
        po_number=_build_number("PO"),
        supplier=supplier,
        warehouse=warehouse,
        requisition=requisition,
        status=PurchaseOrderStatus.DRAFT,
        currency=po_currency,
        notes=notes.strip(),
        created_by=actor,
    )

    subtotal = Decimal("0.00")
    po_lines: list[PurchaseOrderLine] = []
    for item in lines:
        product = products_by_id[item["product_id"]]
        if product.currency != po_currency:
            raise InvalidProcurementOperationError(
                f"Product {product.sku} currency {product.currency} "
                f"does not match PO currency {po_currency}."
            )
        qty = Decimal(item["quantity_ordered"])
        raw_cost = item.get("unit_cost")
        unit_cost = (
            Decimal(raw_cost) if raw_cost is not None else product.unit_cost
        ).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
        line_total = (qty * unit_cost).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        subtotal = (subtotal + line_total).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        po_lines.append(
            PurchaseOrderLine(
                purchase_order=po,
                product=product,
                quantity_ordered=qty,
                unit_cost_snapshot=unit_cost,
                currency=product.currency,
                line_total=line_total,
            )
        )

    PurchaseOrderLine.objects.bulk_create(po_lines)
    po.subtotal_amount = subtotal
    po.tax_amount = Decimal("0.00")
    po.total_amount = subtotal
    po.save(update_fields=["subtotal_amount", "tax_amount", "total_amount", "updated_at"])

    record_audit_event(
        action="procurement.po_created",
        target_type="procurement.PurchaseOrder",
        target_id=str(po.id),
        actor=actor,
        after_values={
            "po_number": po.po_number,
            "supplier_code": supplier.code,
            "status": po.status,
            "total_amount": str(po.total_amount),
            "currency": po.currency,
        },
        request=request,
        company_code=actor.company_code,
    )
    return po


def convert_requisition_to_po(
    *,
    actor,
    requisition: PurchaseRequisition,
    supplier_id,
    notes: str = "",
    request: HttpRequest | None = None,
) -> PurchaseOrder:
    """Convert an APPROVED requisition into a DRAFT PurchaseOrder."""
    with transaction.atomic():
        locked_req = (
            PurchaseRequisition.objects.select_for_update()
            .select_related("warehouse")
            .get(pk=requisition.pk)
        )
        _validate_req_transition(
            current_status=locked_req.status,
            target_status=PurchaseRequisitionStatus.CONVERTED,
        )
        supplier = list_suppliers(company_code=actor.company_code).filter(pk=supplier_id).first()
        if supplier is None or not supplier.is_active:
            raise InvalidProcurementOperationError("Active supplier not found in company scope.")

        req_lines = list(locked_req.lines.select_related("product").all())
        po_line_inputs = [
            {
                "product_id": line.product_id,
                "quantity_ordered": line.quantity,
                "unit_cost": line.estimated_unit_cost,
            }
            for line in req_lines
        ]

        po = _create_po_internal(
            actor=actor,
            supplier=supplier,
            warehouse=locked_req.warehouse,
            lines=po_line_inputs,
            requisition=locked_req,
            notes=notes or f"Converted from {locked_req.requisition_number}",
            request=request,
        )

        before_status = locked_req.status
        locked_req.status = PurchaseRequisitionStatus.CONVERTED
        locked_req.save(update_fields=["status", "updated_at"])
        record_audit_event(
            action="procurement.requisition_converted",
            target_type="procurement.PurchaseRequisition",
            target_id=str(locked_req.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={"status": locked_req.status, "po_number": po.po_number},
            request=request,
            company_code=actor.company_code,
        )
        return po


def create_purchase_order(
    *,
    actor,
    supplier_id,
    warehouse_id,
    lines: list[dict],
    notes: str = "",
    request: HttpRequest | None = None,
) -> PurchaseOrder:
    """Create a DRAFT purchase order directly."""
    if not lines:
        raise InvalidProcurementOperationError("At least one PO line is required.")

    with transaction.atomic():
        supplier = list_suppliers(company_code=actor.company_code).filter(pk=supplier_id).first()
        if supplier is None or not supplier.is_active:
            raise InvalidProcurementOperationError("Active supplier not found in company scope.")

        warehouse = list_warehouses(company_code=actor.company_code).filter(pk=warehouse_id).first()
        if warehouse is None or not warehouse.is_active:
            raise InvalidProcurementOperationError("Active warehouse not found in company scope.")

        return _create_po_internal(
            actor=actor,
            supplier=supplier,
            warehouse=warehouse,
            lines=lines,
            notes=notes,
            request=request,
        )


def issue_purchase_order(
    *,
    actor,
    purchase_order: PurchaseOrder,
    request: HttpRequest | None = None,
) -> PurchaseOrder:
    """Issue a DRAFT PO, enforcing separation of duties (creator != issuer)."""
    with transaction.atomic():
        locked = PurchaseOrder.objects.select_for_update().get(pk=purchase_order.pk)
        if actor.id == locked.created_by_id:
            raise SeparationOfDutiesError(
                "Purchase order creator cannot issue/approve their own purchase order."
            )
        _validate_po_transition(
            current_status=locked.status,
            target_status=PurchaseOrderStatus.ISSUED,
        )
        before_status = locked.status
        locked.status = PurchaseOrderStatus.ISSUED
        locked.issued_by = actor
        locked.issued_at = timezone.now()
        locked.save(update_fields=["status", "issued_by", "issued_at", "updated_at"])

        record_audit_event(
            action="procurement.po_issued",
            target_type="procurement.PurchaseOrder",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={"status": locked.status, "po_number": locked.po_number},
            request=request,
            company_code=actor.company_code,
        )
        return locked


def cancel_purchase_order(
    *,
    actor,
    purchase_order: PurchaseOrder,
    reason: str = "",
    request: HttpRequest | None = None,
) -> PurchaseOrder:
    """Cancel a DRAFT or unreceived ISSUED purchase order."""
    with transaction.atomic():
        locked = PurchaseOrder.objects.select_for_update().get(pk=purchase_order.pk)
        _validate_po_transition(
            current_status=locked.status,
            target_status=PurchaseOrderStatus.CANCELLED,
        )
        before_status = locked.status
        locked.status = PurchaseOrderStatus.CANCELLED
        locked.cancelled_at = timezone.now()
        locked.save(update_fields=["status", "cancelled_at", "updated_at"])

        record_audit_event(
            action="procurement.po_cancelled",
            target_type="procurement.PurchaseOrder",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "po_number": locked.po_number,
                "reason": reason.strip(),
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked


def receive_purchase_order(
    *,
    actor,
    purchase_order: PurchaseOrder,
    lines: list[dict],
    idempotency_key: str,
    receipt_number: str | None = None,
    notes: str = "",
    request: HttpRequest | None = None,
) -> tuple[int, dict, bool]:
    """Idempotently record partial or full goods receipt into inventory ledger and PO."""
    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key or len(cleaned_key) > 128:
        raise InvalidProcurementOperationError(
            "Idempotency-Key header is required and must be 1..128 characters."
        )
    if not lines:
        raise InvalidProcurementOperationError("At least one receipt line is required.")

    effective_receipt_number = (receipt_number or "").strip() or _build_number("GR")
    request_hash = _compute_receipt_hash(
        purchase_order_id=purchase_order.id,
        receipt_number=(receipt_number or "").strip(),
        notes=notes,
        lines=lines,
    )

    with transaction.atomic():
        locked_po = (
            PurchaseOrder.objects.select_for_update()
            .select_related("warehouse")
            .get(pk=purchase_order.pk)
        )

        # Check idempotent replay or duplicate receipt number inside savepoint.
        receipt = None
        try:
            with transaction.atomic():
                receipt = GoodsReceipt.objects.create(
                    company_code=actor.company_code,
                    receipt_number=effective_receipt_number,
                    idempotency_key=cleaned_key,
                    request_hash=request_hash,
                    purchase_order=locked_po,
                    warehouse=locked_po.warehouse,
                    received_by=actor,
                    notes=notes.strip(),
                )
        except IntegrityError:
            existing_by_key = (
                GoodsReceipt.objects.select_for_update()
                .filter(
                    company_code=actor.company_code,
                    purchase_order=locked_po,
                    idempotency_key=cleaned_key,
                )
                .first()
            )
            if existing_by_key is not None:
                if existing_by_key.request_hash != request_hash:
                    raise DuplicateReceiptError(
                        "Idempotency-Key was already used with a different receipt payload."
                    )
                return (
                    int(existing_by_key.response_status or status.HTTP_201_CREATED),
                    existing_by_key.response_body,
                    False,
                )
            raise DuplicateReceiptError(
                f"Receipt number '{effective_receipt_number}' has already been applied."
            )

        if locked_po.status not in (
            PurchaseOrderStatus.ISSUED,
            PurchaseOrderStatus.PARTIALLY_RECEIVED,
        ):
            raise InvalidProcurementTransitionError(
                f"Cannot receive goods for PO in status '{locked_po.status}'."
            )

        po_lines_by_id = {
            po_line.id: po_line
            for po_line in PurchaseOrderLine.objects.select_for_update()
            .select_related("product")
            .filter(purchase_order=locked_po)
            .order_by("id")
        }

        receipt_lines: list[GoodsReceiptLine] = []
        receipt_total_cost = Decimal("0.00")
        for item in lines:
            po_line = po_lines_by_id.get(item["po_line_id"])
            if po_line is None:
                raise InvalidProcurementOperationError(
                    "One or more po_line_id values do not belong to this purchase order."
                )
            qty = Decimal(item["quantity_received"])
            if qty <= Decimal("0"):
                raise InvalidProcurementOperationError("Received quantity must be positive.")
            if po_line.quantity_received + qty > po_line.quantity_ordered:
                raise OverReceiptError(
                    f"Cannot receive {qty} of {po_line.product.sku}; "
                    f"remaining ordered quantity is {po_line.quantity_remaining}."
                )

            inv_tx, _ = record_stock_receipt(
                actor=actor,
                product=po_line.product,
                warehouse=locked_po.warehouse,
                quantity=qty,
                unit_cost=po_line.unit_cost_snapshot,
                reference_type="procurement.GoodsReceipt",
                reference_id=str(receipt.id),
                notes=f"Receipt {receipt.receipt_number} for {locked_po.po_number}",
                request=request,
            )
            receipt_total_cost += inv_tx.total_cost
            po_line.quantity_received += qty
            po_line.save(update_fields=["quantity_received"])

            receipt_lines.append(
                GoodsReceiptLine(
                    goods_receipt=receipt,
                    po_line=po_line,
                    product=po_line.product,
                    quantity_received=qty,
                    unit_cost_snapshot=po_line.unit_cost_snapshot,
                    inventory_transaction_id=inv_tx.id,
                )
            )

        GoodsReceiptLine.objects.bulk_create(receipt_lines)

        before_status = locked_po.status
        all_received = all(
            line.quantity_received == line.quantity_ordered for line in po_lines_by_id.values()
        )
        target_status = (
            PurchaseOrderStatus.RECEIVED
            if all_received
            else PurchaseOrderStatus.PARTIALLY_RECEIVED
        )
        _validate_po_transition(current_status=before_status, target_status=target_status)
        locked_po.status = target_status
        locked_po.save(update_fields=["status", "updated_at"])

        post_goods_receipt_journal(
            actor=actor,
            receipt_id=receipt.id,
            receipt_number=receipt.receipt_number,
            amount=receipt_total_cost,
            request=request,
        )

        record_audit_event(
            action="procurement.goods_received",
            target_type="procurement.PurchaseOrder",
            target_id=str(locked_po.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked_po.status,
                "po_number": locked_po.po_number,
                "receipt_number": receipt.receipt_number,
                "line_count": len(receipt_lines),
            },
            request=request,
            company_code=actor.company_code,
        )

        fresh_receipt = (
            GoodsReceipt.objects.select_related("purchase_order", "warehouse", "received_by")
            .prefetch_related("lines__product", "lines__po_line")
            .get(pk=receipt.pk)
        )
        payload = json.loads(
            JSONRenderer().render(GoodsReceiptSerializer(fresh_receipt).data).decode("utf-8")
        )
        receipt.response_status = status.HTTP_201_CREATED
        receipt.response_body = payload
        receipt.save(update_fields=["response_status", "response_body"])

        return status.HTTP_201_CREATED, payload, True
