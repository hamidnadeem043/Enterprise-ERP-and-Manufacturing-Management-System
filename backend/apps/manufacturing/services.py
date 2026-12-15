"""Transactional manufacturing services: BOM cycle checks, explosion, WO lifecycle, costing."""
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import uuid

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import HttpRequest
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.renderers import JSONRenderer

from apps.audit.services import record_audit_event
from apps.finance.services import post_production_journal
from apps.inventory.models import ProductType
from apps.inventory.selectors import list_products, list_warehouses
from apps.inventory.services import (
    InsufficientStockError,
    issue_reserved_stock_batch,
    record_stock_receipt,
    release_reservation_batch,
    reserve_stock_batch,
)
from apps.manufacturing.models import (
    BOMLine,
    BillOfMaterials,
    ProductionRecord,
    WorkOrder,
    WorkOrderComponent,
    WorkOrderStatus,
)
from apps.manufacturing.selectors import list_boms
from apps.manufacturing.serializers import ProductionRecordSerializer
from apps.procurement.services import propose_requisition_for_shortage
from apps.sales.selectors import list_sales_orders_for_company

QTY_QUANTUM = Decimal("0.0001")
COST_QUANTUM = Decimal("0.0001")

ALLOWED_WO_TRANSITIONS: dict[str, set[str]] = {
    WorkOrderStatus.PLANNED: {WorkOrderStatus.RELEASED, WorkOrderStatus.CANCELLED},
    WorkOrderStatus.RELEASED: {
        WorkOrderStatus.IN_PROGRESS,
        WorkOrderStatus.COMPLETED,
        WorkOrderStatus.CANCELLED,
    },
    WorkOrderStatus.IN_PROGRESS: {
        WorkOrderStatus.IN_PROGRESS,
        WorkOrderStatus.COMPLETED,
        WorkOrderStatus.CANCELLED,
    },
    WorkOrderStatus.COMPLETED: set(),
    WorkOrderStatus.CANCELLED: set(),
}


class BOMCycleError(APIException):
    """Raised when a BOM directly or indirectly causes a product cycle."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "BOM cycle detected: a product cannot directly or indirectly contain itself."
    default_code = "bom_cycle_detected"


class InvalidManufacturingOperationError(APIException):
    """Raised on invalid BOM or work order inputs."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid manufacturing operation."
    default_code = "invalid_manufacturing_operation"


class InvalidWorkOrderTransitionError(APIException):
    """Raised when a work order transition violates the state machine."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Invalid work order state transition."
    default_code = "invalid_work_order_transition"


class MaterialShortageError(APIException):
    """Raised on work order release when one or more BOM components lack available stock."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Insufficient component stock to release work order."
    default_code = "material_shortage"


class OverProductionError(APIException):
    """Raised when attempting to produce more than the work order planned quantity."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Production quantity exceeds remaining planned quantity."
    default_code = "over_production_not_allowed"


class ProductionConflictError(APIException):
    """Raised when a production Idempotency-Key is reused with a different payload."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Idempotency-Key was already used with a different production payload."
    default_code = "production_idempotency_conflict"


def _validate_wo_transition(*, current_status: str, target_status: str) -> None:
    if target_status not in ALLOWED_WO_TRANSITIONS.get(current_status, set()):
        raise InvalidWorkOrderTransitionError(
            f"Cannot transition work order from '{current_status}' to '{target_status}'."
        )


def _build_wo_number() -> str:
    return f"WO-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def _build_active_bom_graph(*, company_code: str) -> dict:
    graph: dict = {}
    active_boms = (
        BillOfMaterials.objects.filter(company_code=company_code, is_active=True)
        .prefetch_related("lines")
    )
    for bom in active_boms:
        graph[bom.product_id] = {line.component_id for line in bom.lines.all()}
    return graph


def _assert_no_bom_cycle(*, company_code: str, parent_product_id, component_ids: list) -> None:
    if parent_product_id in component_ids:
        raise BOMCycleError("BOM cycle detected: a product cannot directly contain itself.")

    graph = _build_active_bom_graph(company_code=company_code)
    graph[parent_product_id] = set(component_ids)

    visited = set()
    stack = list(component_ids)
    while stack:
        current = stack.pop()
        if current == parent_product_id:
            raise BOMCycleError(
                "BOM cycle detected: component graph contains a circular dependency."
            )
        if current in visited:
            continue
        visited.add(current)
        stack.extend(graph.get(current, ()))


def _compute_production_hash(*, work_order_id, quantity_produced: Decimal, notes: str) -> str:
    canonical = {
        "work_order_id": str(work_order_id),
        "quantity_produced": format(quantity_produced.quantize(QTY_QUANTUM), "f"),
        "notes": notes.strip(),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def create_bom(
    *,
    actor,
    product_id,
    lines: list[dict],
    activate: bool = True,
    notes: str = "",
    request: HttpRequest | None = None,
) -> BillOfMaterials:
    """Create a new versioned BOM after cycle detection and product validation."""
    if not lines:
        raise InvalidManufacturingOperationError("At least one BOM component line is required.")

    with transaction.atomic():
        product = list_products(company_code=actor.company_code).filter(pk=product_id).first()
        if product is None or not product.is_active:
            raise InvalidManufacturingOperationError("Active target product not found.")
        if product.product_type == ProductType.RAW_MATERIAL:
            raise InvalidManufacturingOperationError(
                "Raw materials cannot have a Bill of Materials."
            )

        component_ids = [item["component_id"] for item in lines]
        components_by_id = {
            p.id: p
            for p in list_products(company_code=actor.company_code).filter(
                id__in=component_ids, is_active=True
            )
        }
        if len(components_by_id) != len(component_ids):
            raise InvalidManufacturingOperationError(
                "One or more active BOM components were not found."
            )

        _assert_no_bom_cycle(
            company_code=actor.company_code,
            parent_product_id=product.id,
            component_ids=component_ids,
        )

        # Lock existing BOM versions for this product to assign the next version safely.
        existing = BillOfMaterials.objects.select_for_update().filter(
            company_code=actor.company_code, product=product
        )
        max_ver = existing.aggregate(m=Max("version"))["m"] or 0
        next_version = max_ver + 1

        if activate:
            existing.filter(is_active=True).update(is_active=False, updated_at=timezone.now())

        bom = BillOfMaterials.objects.create(
            company_code=actor.company_code,
            product=product,
            version=next_version,
            is_active=activate,
            notes=notes.strip(),
            created_by=actor,
        )
        BOMLine.objects.bulk_create(
            [
                BOMLine(
                    bom=bom,
                    component=components_by_id[item["component_id"]],
                    quantity_per_unit=Decimal(item["quantity_per_unit"]),
                )
                for item in lines
            ]
        )

        record_audit_event(
            action="manufacturing.bom_created",
            target_type="manufacturing.BillOfMaterials",
            target_id=str(bom.id),
            actor=actor,
            after_values={
                "product_sku": product.sku,
                "version": bom.version,
                "is_active": bom.is_active,
                "line_count": len(lines),
            },
            request=request,
            company_code=actor.company_code,
        )
        return bom


def activate_bom(
    *,
    actor,
    bom: BillOfMaterials,
    request: HttpRequest | None = None,
) -> BillOfMaterials:
    """Activate a specific BOM version, deactivating any prior active version."""
    with transaction.atomic():
        locked = BillOfMaterials.objects.select_for_update().get(pk=bom.pk)
        component_ids = list(locked.lines.values_list("component_id", flat=True))
        _assert_no_bom_cycle(
            company_code=actor.company_code,
            parent_product_id=locked.product_id,
            component_ids=component_ids,
        )
        BillOfMaterials.objects.filter(
            company_code=actor.company_code,
            product_id=locked.product_id,
            is_active=True,
        ).exclude(pk=locked.pk).update(is_active=False, updated_at=timezone.now())

        locked.is_active = True
        locked.save(update_fields=["is_active", "updated_at"])
        record_audit_event(
            action="manufacturing.bom_activated",
            target_type="manufacturing.BillOfMaterials",
            target_id=str(locked.id),
            actor=actor,
            after_values={"product_sku": locked.product.sku, "version": locked.version},
            request=request,
            company_code=actor.company_code,
        )
        return locked


def explode_bom_requirements(
    *,
    company_code: str,
    product,
    quantity: Decimal,
    bom: BillOfMaterials | None = None,
) -> dict:
    """Recursively explode multi-level BOMs into total leaf raw-material requirements."""
    if quantity <= Decimal("0"):
        raise InvalidManufacturingOperationError("Explosion quantity must be greater than zero.")

    root_bom = bom or (
        list_boms(company_code=company_code, product_id=product.id, active_only=True).first()
    )
    if root_bom is None:
        raise InvalidManufacturingOperationError(
            f"No active BOM found for product {product.sku}."
        )

    active_boms_by_product = {
        b.product_id: b for b in list_boms(company_code=company_code, active_only=True)
    }

    raw_totals: dict = {}

    def _walk(current_bom: BillOfMaterials, parent_qty: Decimal, path: set) -> None:
        if current_bom.product_id in path:
            raise BOMCycleError("BOM cycle detected during multi-level explosion.")
        next_path = path | {current_bom.product_id}
        for line in current_bom.lines.select_related("component").all():
            needed = (line.quantity_per_unit * parent_qty).quantize(
                QTY_QUANTUM, rounding=ROUND_HALF_UP
            )
            child_bom = active_boms_by_product.get(line.component_id)
            if child_bom is not None:
                _walk(child_bom, needed, next_path)
            else:
                comp = line.component
                entry = raw_totals.get(comp.id)
                if entry is None:
                    raw_totals[comp.id] = {
                        "product_id": str(comp.id),
                        "sku": comp.sku,
                        "name": comp.name,
                        "unit_of_measure": comp.unit_of_measure,
                        "total_quantity": needed,
                        "unit_cost": comp.unit_cost,
                    }
                else:
                    entry["total_quantity"] += needed

    _walk(root_bom, quantity, set())

    raw_materials = []
    total_cost = Decimal("0.0000")
    for entry in sorted(raw_totals.values(), key=lambda x: x["sku"]):
        line_cost = (entry["total_quantity"] * entry["unit_cost"]).quantize(
            COST_QUANTUM, rounding=ROUND_HALF_UP
        )
        total_cost = (total_cost + line_cost).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
        raw_materials.append(
            {
                "product_id": entry["product_id"],
                "sku": entry["sku"],
                "name": entry["name"],
                "unit_of_measure": entry["unit_of_measure"],
                "total_quantity": format(entry["total_quantity"], "f"),
                "unit_cost": format(entry["unit_cost"], "f"),
                "estimated_cost": format(line_cost, "f"),
            }
        )

    return {
        "product_id": product.id,
        "product_sku": product.sku,
        "bom_version": root_bom.version,
        "quantity": format(quantity.quantize(QTY_QUANTUM), "f"),
        "estimated_total_cost": format(total_cost, "f"),
        "raw_materials": raw_materials,
    }


def create_work_order(
    *,
    actor,
    product_id,
    warehouse_id,
    quantity_planned: Decimal,
    bom_id=None,
    sales_order_id=None,
    notes: str = "",
    request: HttpRequest | None = None,
) -> WorkOrder:
    """Create a PLANNED work order and snapshot BOM component quantities and costs."""
    if quantity_planned <= Decimal("0"):
        raise InvalidManufacturingOperationError("Planned quantity must be greater than zero.")

    with transaction.atomic():
        product = list_products(company_code=actor.company_code).filter(pk=product_id).first()
        if product is None or not product.is_active:
            raise InvalidManufacturingOperationError("Active product not found in company scope.")

        warehouse = list_warehouses(company_code=actor.company_code).filter(pk=warehouse_id).first()
        if warehouse is None or not warehouse.is_active:
            raise InvalidManufacturingOperationError("Active warehouse not found in company scope.")

        bom_qs = list_boms(company_code=actor.company_code, product_id=product.id)
        bom = bom_qs.filter(pk=bom_id).first() if bom_id else bom_qs.filter(is_active=True).first()
        if bom is None:
            raise InvalidManufacturingOperationError(
                f"No BOM found for product {product.sku}."
            )

        sales_order = None
        if sales_order_id is not None:
            sales_order = (
                list_sales_orders_for_company(company_code=actor.company_code)
                .filter(pk=sales_order_id)
                .first()
            )
            if sales_order is None:
                raise InvalidManufacturingOperationError("Linked sales order not found.")

        bom_lines = list(bom.lines.select_related("component").all())
        if not bom_lines:
            raise InvalidManufacturingOperationError("Selected BOM has no component lines.")

        wo_currency = getattr(settings, "ERP_BASE_CURRENCY", "USD")
        est_unit_cost = Decimal("0.0000")
        components: list[WorkOrderComponent] = []
        wo = WorkOrder.objects.create(
            company_code=actor.company_code,
            work_order_number=_build_wo_number(),
            product=product,
            bom=bom,
            warehouse=warehouse,
            sales_order=sales_order,
            status=WorkOrderStatus.PLANNED,
            quantity_planned=quantity_planned,
            currency=wo_currency,
            notes=notes.strip(),
            created_by=actor,
        )

        for bl in bom_lines:
            unit_cost_snap = bl.component.unit_cost.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
            req_qty = (bl.quantity_per_unit * quantity_planned).quantize(
                QTY_QUANTUM, rounding=ROUND_HALF_UP
            )
            est_unit_cost = (
                est_unit_cost + (bl.quantity_per_unit * unit_cost_snap)
            ).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
            components.append(
                WorkOrderComponent(
                    work_order=wo,
                    component=bl.component,
                    quantity_per_unit=bl.quantity_per_unit,
                    quantity_required=req_qty,
                    unit_cost_snapshot=unit_cost_snap,
                    currency=bl.component.currency,
                )
            )

        WorkOrderComponent.objects.bulk_create(components)
        wo.estimated_unit_cost = est_unit_cost
        wo.save(update_fields=["estimated_unit_cost", "updated_at"])

        record_audit_event(
            action="manufacturing.work_order_created",
            target_type="manufacturing.WorkOrder",
            target_id=str(wo.id),
            actor=actor,
            after_values={
                "work_order_number": wo.work_order_number,
                "product_sku": product.sku,
                "bom_version": bom.version,
                "quantity_planned": str(wo.quantity_planned),
                "estimated_unit_cost": str(wo.estimated_unit_cost),
                "status": wo.status,
            },
            request=request,
            company_code=actor.company_code,
        )
        return wo


def release_work_order(
    *,
    actor,
    work_order: WorkOrder,
    create_shortage_requisition: bool = False,
    request: HttpRequest | None = None,
) -> WorkOrder:
    """Release a PLANNED work order by atomically reserving all components.

    If any component lacks available stock, the entire transaction rolls back and
    MaterialShortageError is raised with exact shortages and optional draft PR.
    """
    shortage_requirements: list[dict] = []
    wo_number = work_order.work_order_number
    wo_warehouse_id = work_order.warehouse_id

    try:
        with transaction.atomic():
            locked = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
            _validate_wo_transition(
                current_status=locked.status,
                target_status=WorkOrderStatus.RELEASED,
            )
            components = list(
                WorkOrderComponent.objects.select_for_update()
                .filter(work_order=locked)
                .order_by("component_id")
            )
            components_by_id = list_products(company_code=actor.company_code).in_bulk(
                [c.component_id for c in components]
            )
            shortage_requirements = [
                {"product_id": comp.component_id, "needed_quantity": comp.quantity_required}
                for comp in components
            ]
            wo_number = locked.work_order_number
            wo_warehouse_id = locked.warehouse_id

            reserve_items = [
                (components_by_id[comp.component_id], locked.warehouse, comp.quantity_required)
                for comp in components
            ]
            reserve_stock_batch(
                actor=actor,
                items=reserve_items,
                reference_type="manufacturing.WorkOrder",
                reference_id=str(locked.id),
                notes=f"Reserved components for {locked.work_order_number}",
            )

            for comp in components:
                comp.quantity_reserved = comp.quantity_required
                comp.save(update_fields=["quantity_reserved"])

            before_status = locked.status
            locked.status = WorkOrderStatus.RELEASED
            locked.released_at = timezone.now()
            locked.save(update_fields=["status", "released_at", "updated_at"])

            record_audit_event(
                action="manufacturing.work_order_released",
                target_type="manufacturing.WorkOrder",
                target_id=str(locked.id),
                actor=actor,
                before_values={"status": before_status},
                after_values={
                    "status": locked.status,
                    "work_order_number": locked.work_order_number,
                },
                request=request,
                company_code=actor.company_code,
            )
            return locked
    except InsufficientStockError:
        shortages, suggested_req = propose_requisition_for_shortage(
            actor=actor,
            warehouse_id=wo_warehouse_id,
            requirements=shortage_requirements,
            reason=f"Component shortage for work order {wo_number}",
            source_reference_type="manufacturing.WorkOrder",
            source_reference_id=str(work_order.id),
            auto_create_draft=create_shortage_requisition,
            request=request,
        )
        raise MaterialShortageError(
            detail={
                "message": f"Insufficient component stock to release {wo_number}.",
                "shortages": shortages,
                "suggested_requisition_id": str(suggested_req.id) if suggested_req else None,
            }
        )


def record_production(
    *,
    actor,
    work_order: WorkOrder,
    quantity_produced: Decimal,
    idempotency_key: str,
    notes: str = "",
    request: HttpRequest | None = None,
) -> tuple[int, dict, bool]:
    """Idempotently consume reserved components and receive finished goods in one transaction."""
    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key or len(cleaned_key) > 128:
        raise InvalidManufacturingOperationError(
            "Idempotency-Key header is required and must be 1..128 characters."
        )
    if quantity_produced <= Decimal("0"):
        raise InvalidManufacturingOperationError("Produced quantity must be greater than zero.")

    request_hash = _compute_production_hash(
        work_order_id=work_order.id,
        quantity_produced=quantity_produced,
        notes=notes,
    )

    with transaction.atomic():
        locked_wo = WorkOrder.objects.select_for_update().get(pk=work_order.pk)

        record = None
        try:
            with transaction.atomic():
                record = ProductionRecord.objects.create(
                    company_code=actor.company_code,
                    work_order=locked_wo,
                    idempotency_key=cleaned_key,
                    request_hash=request_hash,
                    quantity_produced=quantity_produced,
                    recorded_by=actor,
                    notes=notes.strip(),
                )
        except IntegrityError:
            existing = ProductionRecord.objects.select_for_update().get(
                company_code=actor.company_code,
                work_order=locked_wo,
                idempotency_key=cleaned_key,
            )
            if existing.request_hash != request_hash:
                raise ProductionConflictError()
            return (
                int(existing.response_status or status.HTTP_201_CREATED),
                existing.response_body,
                False,
            )

        if locked_wo.status not in (WorkOrderStatus.RELEASED, WorkOrderStatus.IN_PROGRESS):
            raise InvalidWorkOrderTransitionError(
                f"Cannot record production for work order in status '{locked_wo.status}'."
            )
        new_total_produced = locked_wo.quantity_produced + quantity_produced
        if new_total_produced > locked_wo.quantity_planned:
            raise OverProductionError(
                f"Cannot produce {quantity_produced}; remaining planned quantity is "
                f"{locked_wo.quantity_remaining}."
            )

        components = list(
            WorkOrderComponent.objects.select_for_update()
            .filter(work_order=locked_wo)
            .order_by("component_id")
        )
        components_by_id = list_products(company_code=actor.company_code).in_bulk(
            [c.component_id for c in components]
        )

        consume_items = []
        run_consumed_cost = Decimal("0.0000")
        for comp in components:
            cumulative_target = (
                comp.quantity_required * new_total_produced / locked_wo.quantity_planned
            ).quantize(QTY_QUANTUM, rounding=ROUND_HALF_UP)
            consume_qty = cumulative_target - comp.quantity_consumed
            if consume_qty > Decimal("0"):
                consume_items.append(
                    (components_by_id[comp.component_id], locked_wo.warehouse, consume_qty)
                )
                comp_cost = (consume_qty * comp.unit_cost_snapshot).quantize(
                    COST_QUANTUM, rounding=ROUND_HALF_UP
                )
                run_consumed_cost = (run_consumed_cost + comp_cost).quantize(
                    COST_QUANTUM, rounding=ROUND_HALF_UP
                )
                comp.quantity_consumed += consume_qty
                comp.quantity_reserved -= consume_qty
                comp.save(update_fields=["quantity_consumed", "quantity_reserved"])

        issue_results = []
        if consume_items:
            issue_results = issue_reserved_stock_batch(
                actor=actor,
                items=consume_items,
                reference_type="manufacturing.WorkOrder",
                reference_id=str(locked_wo.id),
                notes=f"Consumed for {locked_wo.work_order_number}",
            )

        actual_gl_cost = sum(
            (tx.total_cost for tx, _ in issue_results), Decimal("0.00")
        )
        if issue_results and actual_gl_cost > Decimal("0.00"):
            run_consumed_cost = actual_gl_cost.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)

        unit_cost_computed = (run_consumed_cost / quantity_produced).quantize(
            COST_QUANTUM, rounding=ROUND_HALF_UP
        )

        record_stock_receipt(
            actor=actor,
            product=locked_wo.product,
            warehouse=locked_wo.warehouse,
            quantity=quantity_produced,
            unit_cost=unit_cost_computed,
            total_cost=actual_gl_cost,
            reference_type="manufacturing.WorkOrder",
            reference_id=str(locked_wo.id),
            notes=f"Produced by {locked_wo.work_order_number}",
            request=request,
        )

        post_production_journal(
            actor=actor,
            production_record_id=record.id,
            work_order_number=locked_wo.work_order_number,
            amount=actual_gl_cost,
            request=request,
        )

        before_status = locked_wo.status
        locked_wo.quantity_produced = new_total_produced
        locked_wo.total_consumed_cost = (
            locked_wo.total_consumed_cost + run_consumed_cost
        ).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
        locked_wo.actual_unit_cost = (
            locked_wo.total_consumed_cost / new_total_produced
        ).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)

        if locked_wo.started_at is None:
            locked_wo.started_at = timezone.now()

        if new_total_produced == locked_wo.quantity_planned:
            target_status = WorkOrderStatus.COMPLETED
            locked_wo.completed_at = timezone.now()
        else:
            target_status = WorkOrderStatus.IN_PROGRESS

        _validate_wo_transition(current_status=before_status, target_status=target_status)
        locked_wo.status = target_status
        locked_wo.save(
            update_fields=[
                "quantity_produced",
                "total_consumed_cost",
                "actual_unit_cost",
                "started_at",
                "completed_at",
                "status",
                "updated_at",
            ]
        )

        record.consumed_cost = run_consumed_cost
        record.unit_cost_computed = unit_cost_computed
        record.save(update_fields=["consumed_cost", "unit_cost_computed"])

        record_audit_event(
            action="manufacturing.production_recorded",
            target_type="manufacturing.WorkOrder",
            target_id=str(locked_wo.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "work_order_number": locked_wo.work_order_number,
                "quantity_produced_now": str(quantity_produced),
                "total_produced": str(locked_wo.quantity_produced),
                "unit_cost_computed": str(unit_cost_computed),
                "status": locked_wo.status,
            },
            request=request,
            company_code=actor.company_code,
        )

        if locked_wo.status == WorkOrderStatus.COMPLETED:
            record_audit_event(
                action="manufacturing.work_order_completed",
                target_type="manufacturing.WorkOrder",
                target_id=str(locked_wo.id),
                actor=actor,
                after_values={
                    "work_order_number": locked_wo.work_order_number,
                    "actual_unit_cost": str(locked_wo.actual_unit_cost),
                },
                request=request,
                company_code=actor.company_code,
            )

        fresh_record = ProductionRecord.objects.select_related("work_order", "recorded_by").get(
            pk=record.pk
        )
        payload = json.loads(
            JSONRenderer().render(ProductionRecordSerializer(fresh_record).data).decode("utf-8")
        )
        record.response_status = status.HTTP_201_CREATED
        record.response_body = payload
        record.save(update_fields=["response_status", "response_body"])
        return status.HTTP_201_CREATED, payload, True


def complete_work_order(
    *,
    actor,
    work_order: WorkOrder,
    request: HttpRequest | None = None,
) -> WorkOrder:
    """Manually complete a RELEASED or IN_PROGRESS work order and release unused reservations."""
    with transaction.atomic():
        locked = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
        _validate_wo_transition(
            current_status=locked.status,
            target_status=WorkOrderStatus.COMPLETED,
        )
        components = list(
            WorkOrderComponent.objects.select_for_update()
            .filter(work_order=locked)
            .order_by("component_id")
        )
        components_by_id = list_products(company_code=actor.company_code).in_bulk(
            [c.component_id for c in components]
        )
        release_items = [
            (components_by_id[comp.component_id], locked.warehouse, comp.quantity_reserved)
            for comp in components
            if comp.quantity_reserved > Decimal("0")
        ]
        if release_items:
            release_reservation_batch(
                actor=actor,
                items=release_items,
                reference_type="manufacturing.WorkOrder",
                reference_id=str(locked.id),
                notes=f"Released unused reservations on completion of {locked.work_order_number}",
            )
            for comp in components:
                if comp.quantity_reserved > Decimal("0"):
                    comp.quantity_reserved = Decimal("0.0000")
                    comp.save(update_fields=["quantity_reserved"])

        before_status = locked.status
        locked.status = WorkOrderStatus.COMPLETED
        locked.completed_at = timezone.now()
        locked.save(update_fields=["status", "completed_at", "updated_at"])

        record_audit_event(
            action="manufacturing.work_order_completed",
            target_type="manufacturing.WorkOrder",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "work_order_number": locked.work_order_number,
                "quantity_produced": str(locked.quantity_produced),
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked


def cancel_work_order(
    *,
    actor,
    work_order: WorkOrder,
    reason: str = "",
    request: HttpRequest | None = None,
) -> WorkOrder:
    """Cancel a PLANNED, RELEASED, or IN_PROGRESS work order, releasing unconsumed reservations."""
    with transaction.atomic():
        locked = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
        _validate_wo_transition(
            current_status=locked.status,
            target_status=WorkOrderStatus.CANCELLED,
        )
        before_status = locked.status
        if before_status in (WorkOrderStatus.RELEASED, WorkOrderStatus.IN_PROGRESS):
            components = list(
                WorkOrderComponent.objects.select_for_update()
                .filter(work_order=locked)
                .order_by("component_id")
            )
            components_by_id = list_products(company_code=actor.company_code).in_bulk(
                [c.component_id for c in components]
            )
            release_items = [
                (components_by_id[comp.component_id], locked.warehouse, comp.quantity_reserved)
                for comp in components
                if comp.quantity_reserved > Decimal("0")
            ]
            if release_items:
                release_reservation_batch(
                    actor=actor,
                    items=release_items,
                    reference_type="manufacturing.WorkOrder",
                    reference_id=str(locked.id),
                    notes=f"Cancelled {locked.work_order_number}: {reason.strip()}".strip(),
                )
                for comp in components:
                    comp.quantity_reserved = Decimal("0.0000")
                    comp.save(update_fields=["quantity_reserved"])

        locked.status = WorkOrderStatus.CANCELLED
        locked.cancelled_at = timezone.now()
        locked.save(update_fields=["status", "cancelled_at", "updated_at"])

        record_audit_event(
            action="manufacturing.work_order_cancelled",
            target_type="manufacturing.WorkOrder",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "work_order_number": locked.work_order_number,
                "reason": reason.strip(),
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked
