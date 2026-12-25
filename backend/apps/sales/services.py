"""Transactional sales services: idempotency, state machine, price snapshots, and stock."""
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
from apps.finance.services import post_sales_dispatch_journal
from apps.inventory.selectors import list_products, list_warehouses
from apps.inventory.services import (
    issue_reserved_stock_batch,
    release_reservation_batch,
    reserve_stock_batch,
)
from apps.sales.models import (
    Customer,
    IdempotencyRecord,
    SalesOrder,
    SalesOrderLine,
    SalesOrderPriority,
    SalesOrderStatus,
)
from apps.sales.selectors import list_customers
from apps.sales.serializers import SalesOrderSerializer

MONEY_QUANTUM = Decimal("0.01")
ORDER_CREATE_ENDPOINT = "sales.order.create"

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    SalesOrderStatus.DRAFT: {SalesOrderStatus.RESERVED, SalesOrderStatus.CANCELLED},
    SalesOrderStatus.RESERVED: {SalesOrderStatus.DISPATCHED, SalesOrderStatus.CANCELLED},
    SalesOrderStatus.DISPATCHED: set(),
    SalesOrderStatus.CANCELLED: set(),
}


class IdempotencyConflictError(APIException):
    """Raised when an Idempotency-Key is reused with a different request payload."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Idempotency-Key was already used with a different request payload."
    default_code = "idempotency_conflict"


class InvalidOrderTransitionError(APIException):
    """Raised when an order state transition violates the sales order state machine."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Invalid sales order state transition."
    default_code = "invalid_order_transition"


class InvalidSalesOperationError(APIException):
    """Raised for invalid customer/order inputs."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid sales operation."
    default_code = "invalid_sales_operation"


def _compute_order_request_hash(
    *,
    customer_id,
    warehouse_id,
    auto_reserve: bool,
    priority: str,
    notes: str,
    lines: list[dict],
) -> str:
    canonical = {
        "customer_id": str(customer_id),
        "warehouse_id": str(warehouse_id),
        "auto_reserve": bool(auto_reserve),
        "priority": priority,
        "notes": notes.strip(),
        "lines": [
            {
                "product_id": str(item["product_id"]),
                "quantity": format(Decimal(item["quantity"]).quantize(Decimal("0.0001")), "f"),
            }
            for item in lines
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_transition(*, current_status: str, target_status: str) -> None:
    if target_status not in ALLOWED_TRANSITIONS.get(current_status, set()):
        raise InvalidOrderTransitionError(
            f"Cannot transition sales order from '{current_status}' to '{target_status}'."
        )


def _build_order_number() -> str:
    return f"SO-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def create_customer(
    *,
    actor,
    code: str,
    name: str,
    email: str = "",
    phone: str = "",
    billing_address: str = "",
    request: HttpRequest | None = None,
) -> Customer:
    """Create a customer within the actor's company scope and audit it."""
    with transaction.atomic():
        customer = Customer.objects.create(
            company_code=actor.company_code,
            code=code.strip().upper(),
            name=name.strip(),
            email=email.strip().lower(),
            phone=phone.strip(),
            billing_address=billing_address.strip(),
            created_by=actor,
        )
        record_audit_event(
            action="sales.customer_created",
            target_type="sales.Customer",
            target_id=str(customer.id),
            actor=actor,
            after_values={"code": customer.code, "name": customer.name},
            request=request,
            company_code=actor.company_code,
        )
        return customer


def update_customer(
    *,
    actor,
    customer: Customer,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    billing_address: str | None = None,
    is_active: bool | None = None,
    request: HttpRequest | None = None,
) -> Customer:
    """Update customer details with audit logging."""
    with transaction.atomic():
        locked = Customer.objects.select_for_update().get(pk=customer.pk)
        before = {
            "name": locked.name,
            "email": locked.email,
            "is_active": locked.is_active,
        }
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
        if billing_address is not None and billing_address.strip() != locked.billing_address:
            locked.billing_address = billing_address.strip()
            changed.append("billing_address")
        if is_active is not None and is_active != locked.is_active:
            locked.is_active = is_active
            changed.append("is_active")

        if changed:
            changed.append("updated_at")
            locked.save(update_fields=changed)
            record_audit_event(
                action="sales.customer_updated",
                target_type="sales.Customer",
                target_id=str(locked.id),
                actor=actor,
                before_values=before,
                after_values={
                    "name": locked.name,
                    "email": locked.email,
                    "is_active": locked.is_active,
                },
                request=request,
                company_code=actor.company_code,
            )
        return locked


def create_sales_order(
    *,
    actor,
    customer_id,
    warehouse_id,
    lines: list[dict],
    idempotency_key: str,
    auto_reserve: bool = True,
    priority: str = SalesOrderPriority.STANDARD,
    notes: str = "",
    request: HttpRequest | None = None,
) -> tuple[int, dict, bool]:
    """Idempotently create a sales order, snapshot prices, and optionally reserve stock.

    Returns (http_status, serialized_order_dict, created_new).
    """
    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key or len(cleaned_key) > 128:
        raise InvalidSalesOperationError(
            "Idempotency-Key header is required and must be 1..128 characters."
        )

    request_hash = _compute_order_request_hash(
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        auto_reserve=auto_reserve,
        priority=priority,
        notes=notes,
        lines=lines,
    )

    with transaction.atomic():
        record = None
        try:
            with transaction.atomic():
                record = IdempotencyRecord.objects.create(
                    company_code=actor.company_code,
                    user=actor,
                    endpoint=ORDER_CREATE_ENDPOINT,
                    idempotency_key=cleaned_key,
                    request_hash=request_hash,
                )
        except IntegrityError:
            existing = IdempotencyRecord.objects.select_for_update().get(
                user=actor,
                endpoint=ORDER_CREATE_ENDPOINT,
                idempotency_key=cleaned_key,
            )
            if existing.request_hash != request_hash:
                raise IdempotencyConflictError()
            return (
                int(existing.response_status or status.HTTP_201_CREATED),
                existing.response_body,
                False,
            )

        customer = list_customers(company_code=actor.company_code).filter(pk=customer_id).first()
        if customer is None or not customer.is_active:
            raise InvalidSalesOperationError("Active customer not found in company scope.")

        warehouse = list_warehouses(company_code=actor.company_code).filter(pk=warehouse_id).first()
        if warehouse is None or not warehouse.is_active:
            raise InvalidSalesOperationError("Active warehouse not found in company scope.")

        product_ids = [item["product_id"] for item in lines]
        products_by_id = {
            p.id: p
            for p in list_products(company_code=actor.company_code).filter(
                id__in=product_ids, is_active=True
            )
        }
        if len(products_by_id) != len(product_ids):
            raise InvalidSalesOperationError("One or more active products were not found.")

        order_currency = getattr(settings, "ERP_BASE_CURRENCY", "USD")
        order = SalesOrder.objects.create(
            company_code=actor.company_code,
            order_number=_build_order_number(),
            customer=customer,
            warehouse=warehouse,
            status=SalesOrderStatus.DRAFT,
            priority=priority,
            currency=order_currency,
            notes=notes.strip(),
            created_by=actor,
        )

        subtotal = Decimal("0.00")
        order_lines: list[SalesOrderLine] = []
        reserve_items = []

        for item in lines:
            product = products_by_id[item["product_id"]]
            if product.currency != order_currency:
                raise InvalidSalesOperationError(
                    f"Product {product.sku} currency {product.currency} "
                    f"does not match order currency {order_currency}."
                )
            qty = Decimal(item["quantity"])
            unit_price = product.unit_price.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
            line_total = (qty * unit_price).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
            subtotal = (subtotal + line_total).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)

            order_lines.append(
                SalesOrderLine(
                    order=order,
                    product=product,
                    quantity=qty,
                    unit_price_snapshot=unit_price,
                    currency=product.currency,
                    line_total=line_total,
                )
            )
            reserve_items.append((product, warehouse, qty))

        SalesOrderLine.objects.bulk_create(order_lines)

        tax_amount = Decimal("0.00")
        total_amount = (subtotal + tax_amount).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        order.subtotal_amount = subtotal
        order.tax_amount = tax_amount
        order.total_amount = total_amount

        if auto_reserve:
            reserve_stock_batch(
                actor=actor,
                items=reserve_items,
                reference_type="sales.SalesOrder",
                reference_id=str(order.id),
                notes=f"Reserved for {order.order_number}",
            )
            order.status = SalesOrderStatus.RESERVED
            order.reserved_at = timezone.now()

        order.save(
            update_fields=[
                "subtotal_amount",
                "tax_amount",
                "total_amount",
                "status",
                "reserved_at",
                "updated_at",
            ]
        )

        record_audit_event(
            action="sales.order_created",
            target_type="sales.SalesOrder",
            target_id=str(order.id),
            actor=actor,
            after_values={
                "order_number": order.order_number,
                "customer_code": customer.code,
                "warehouse_code": warehouse.code,
                "status": order.status,
                "total_amount": str(order.total_amount),
                "currency": order.currency,
                "line_count": len(order_lines),
            },
            request=request,
            company_code=actor.company_code,
        )

        # Reload with relations for deterministic response caching.
        fresh_order = (
            SalesOrder.objects.select_related("customer", "warehouse", "created_by")
            .prefetch_related("lines__product")
            .get(pk=order.pk)
        )
        payload = json.loads(
            JSONRenderer().render(SalesOrderSerializer(fresh_order).data).decode("utf-8")
        )
        record.response_status = status.HTTP_201_CREATED
        record.response_body = payload
        record.order_id = order.id
        record.save(update_fields=["response_status", "response_body", "order_id"])

        return status.HTTP_201_CREATED, payload, True


def reserve_sales_order(
    *,
    actor,
    order: SalesOrder,
    request: HttpRequest | None = None,
) -> SalesOrder:
    """Transition a DRAFT order to RESERVED and lock/reserve stock atomically."""
    with transaction.atomic():
        locked = (
            SalesOrder.objects.select_for_update()
            .select_related("warehouse")
            .get(pk=order.pk)
        )
        _validate_transition(current_status=locked.status, target_status=SalesOrderStatus.RESERVED)

        lines = list(locked.lines.select_related("product").all())
        items = [(line.product, locked.warehouse, line.quantity) for line in lines]
        reserve_stock_batch(
            actor=actor,
            items=items,
            reference_type="sales.SalesOrder",
            reference_id=str(locked.id),
            notes=f"Reserved for {locked.order_number}",
        )

        before_status = locked.status
        locked.status = SalesOrderStatus.RESERVED
        locked.reserved_at = timezone.now()
        locked.save(update_fields=["status", "reserved_at", "updated_at"])

        record_audit_event(
            action="sales.order_reserved",
            target_type="sales.SalesOrder",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={"status": locked.status, "order_number": locked.order_number},
            request=request,
            company_code=actor.company_code,
        )
        return locked


def cancel_sales_order(
    *,
    actor,
    order: SalesOrder,
    reason: str = "",
    request: HttpRequest | None = None,
) -> SalesOrder:
    """Cancel a DRAFT or RESERVED order and release stock reservations atomically."""
    with transaction.atomic():
        locked = (
            SalesOrder.objects.select_for_update()
            .select_related("warehouse")
            .get(pk=order.pk)
        )
        _validate_transition(
            current_status=locked.status,
            target_status=SalesOrderStatus.CANCELLED,
        )

        before_status = locked.status
        if before_status == SalesOrderStatus.RESERVED:
            lines = list(locked.lines.select_related("product").all())
            items = [(line.product, locked.warehouse, line.quantity) for line in lines]
            release_reservation_batch(
                actor=actor,
                items=items,
                reference_type="sales.SalesOrder",
                reference_id=str(locked.id),
                notes=f"Cancelled {locked.order_number}: {reason.strip()}".strip(),
            )

        locked.status = SalesOrderStatus.CANCELLED
        locked.cancelled_at = timezone.now()
        locked.save(update_fields=["status", "cancelled_at", "updated_at"])

        record_audit_event(
            action="sales.order_cancelled",
            target_type="sales.SalesOrder",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "order_number": locked.order_number,
                "reason": reason.strip(),
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked


def dispatch_sales_order(
    *,
    actor,
    order: SalesOrder,
    request: HttpRequest | None = None,
) -> SalesOrder:
    """Dispatch a RESERVED order, issuing reserved stock atomically."""
    with transaction.atomic():
        locked = (
            SalesOrder.objects.select_for_update()
            .select_related("warehouse")
            .get(pk=order.pk)
        )
        _validate_transition(
            current_status=locked.status,
            target_status=SalesOrderStatus.DISPATCHED,
        )

        lines = list(locked.lines.select_related("product").all())
        items = [(line.product, locked.warehouse, line.quantity) for line in lines]
        issue_results = issue_reserved_stock_batch(
            actor=actor,
            items=items,
            reference_type="sales.SalesOrder",
            reference_id=str(locked.id),
            notes=f"Dispatched {locked.order_number}",
        )

        before_status = locked.status
        locked.status = SalesOrderStatus.DISPATCHED
        locked.dispatched_at = timezone.now()
        locked.save(update_fields=["status", "dispatched_at", "updated_at"])

        post_sales_dispatch_journal(
            actor=actor,
            order_id=locked.id,
            order_number=locked.order_number,
            dispatched_items=[(tx.product.product_type, tx.total_cost) for tx, _ in issue_results],
            request=request,
        )

        record_audit_event(
            action="sales.order_dispatched",
            target_type="sales.SalesOrder",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={"status": locked.status, "order_number": locked.order_number},
            request=request,
            company_code=actor.company_code,
        )
        return locked


def get_sales_order_lifecycle(*, actor, order: SalesOrder) -> dict:
    """Build RBAC-safe Order-to-Cash 5-stage progress for a sales order."""
    from apps.finance.permissions import FINANCE_READ_ROLES
    from apps.finance.selectors import list_invoices
    from apps.manufacturing.permissions import MANUFACTURING_READ_ROLES
    from apps.manufacturing.selectors import list_work_orders
    from apps.procurement.permissions import REQUISITION_READ_ROLES
    from apps.procurement.selectors import list_requisitions

    is_cancelled = order.status == SalesOrderStatus.CANCELLED
    is_reserved = order.reserved_at is not None or order.status in (
        SalesOrderStatus.RESERVED,
        SalesOrderStatus.DISPATCHED,
    )
    reserved_state = (
        "completed"
        if is_reserved
        else ("cancelled" if is_cancelled else "current")
    )

    work_orders = list(
        list_work_orders(company_code=actor.company_code).filter(sales_order=order)
    )
    wo_ids = [str(w.id) for w in work_orders]

    reqs = list(
        list_requisitions(company_code=actor.company_code).filter(
            source_reference_type="sales.SalesOrder",
            source_reference_id=str(order.id),
        )
    )
    if wo_ids:
        reqs.extend(
            list(
                list_requisitions(company_code=actor.company_code).filter(
                    source_reference_type="manufacturing.WorkOrder",
                    source_reference_id__in=wo_ids,
                )
            )
        )

    can_read_pr = actor.role in REQUISITION_READ_ROLES
    if reqs:
        if all(r.status == "converted" for r in reqs):
            proc_state = "completed"
        elif any(r.status in ("draft", "submitted", "approved") for r in reqs):
            proc_state = "current"
        else:
            proc_state = "pending"
        proc_ref = reqs[0].requisition_number if can_read_pr else None
        proc_id = reqs[0].id if can_read_pr else None
    else:
        proc_state = "cancelled" if is_cancelled else "pending"
        proc_ref = None
        proc_id = None

    can_read_wo = actor.role in MANUFACTURING_READ_ROLES
    if work_orders:
        if all(w.status == "completed" for w in work_orders):
            mfg_state = "completed"
        elif any(w.status in ("planned", "released", "in_progress") for w in work_orders):
            mfg_state = "current"
        else:
            mfg_state = "cancelled" if is_cancelled else "pending"
        mfg_ref = work_orders[0].work_order_number if can_read_wo else None
        mfg_id = work_orders[0].id if can_read_wo else None
    else:
        mfg_state = "cancelled" if is_cancelled else "pending"
        mfg_ref = None
        mfg_id = None

    if order.status == SalesOrderStatus.DISPATCHED:
        disp_state = "completed"
    elif order.status == SalesOrderStatus.RESERVED:
        disp_state = "current"
    elif is_cancelled:
        disp_state = "cancelled"
    else:
        disp_state = "pending"

    can_read_fin = actor.role in FINANCE_READ_ROLES
    invoice = (
        list_invoices(company_code=actor.company_code)
        .filter(sales_order=order)
        .exclude(status="void")
        .first()
    )
    if invoice is not None:
        inv_state = "completed"
        inv_ref = invoice.invoice_number if can_read_fin else None
        inv_id = invoice.id if can_read_fin else None
        inv_ts = invoice.created_at
    elif order.status == SalesOrderStatus.DISPATCHED:
        inv_state = "current"
        inv_ref = None
        inv_id = None
        inv_ts = None
    else:
        inv_state = "cancelled" if is_cancelled else "pending"
        inv_ref = None
        inv_id = None
        inv_ts = None

    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "stages": [
            {
                "key": "reserved",
                "label": "Reserved",
                "state": reserved_state,
                "reference": order.order_number if is_reserved else None,
                "detail_id": order.id if is_reserved else None,
                "timestamp": order.reserved_at,
            },
            {
                "key": "procurement",
                "label": "Procurement",
                "state": proc_state,
                "reference": proc_ref,
                "detail_id": proc_id,
                "timestamp": reqs[0].created_at if reqs else None,
            },
            {
                "key": "production",
                "label": "Production",
                "state": mfg_state,
                "reference": mfg_ref,
                "detail_id": mfg_id,
                "timestamp": work_orders[0].completed_at if work_orders else None,
            },
            {
                "key": "dispatched",
                "label": "Dispatched",
                "state": disp_state,
                "reference": order.order_number if disp_state == "completed" else None,
                "detail_id": order.id if disp_state == "completed" else None,
                "timestamp": order.dispatched_at,
            },
            {
                "key": "invoiced",
                "label": "Invoiced",
                "state": inv_state,
                "reference": inv_ref,
                "detail_id": inv_id,
                "timestamp": inv_ts,
            },
        ],
    }
