"""Transactional inventory services with row-level select_for_update() locking."""
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import IntegrityError, transaction
from config.metrics import observe_stock_operation
from django.http import HttpRequest
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.audit.services import record_audit_event
from apps.inventory.models import (
    InventoryTransaction,
    Product,
    StockBalance,
    TransactionType,
    Warehouse,
)


class InsufficientStockError(APIException):
    """Raised when available or on-hand stock cannot satisfy a reservation or issue."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Insufficient available stock for this operation."
    default_code = "insufficient_stock"


class InvalidInventoryOperationError(APIException):
    """Raised on invalid inventory state transitions or non-positive quantities."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid inventory operation."
    default_code = "invalid_inventory_operation"


def _lock_stock_balance(
    *,
    company_code: str,
    product: Product,
    warehouse: Warehouse,
) -> StockBalance:
    """Ensure a StockBalance row exists and acquire a PostgreSQL FOR UPDATE lock."""
    try:
        with transaction.atomic():
            StockBalance.objects.get_or_create(
                company_code=company_code,
                product=product,
                warehouse=warehouse,
            )
    except IntegrityError:
        # Another concurrent transaction inserted the row first; lock it below.
        pass

    return StockBalance.objects.select_for_update().get(
        company_code=company_code,
        product=product,
        warehouse=warehouse,
    )


def _lock_stock_balances_for_items(
    *,
    company_code: str,
    items: list[tuple[Product, Warehouse]],
) -> dict[tuple[str, str], StockBalance]:
    """Ensure and lock StockBalance rows in deterministic (product_id, warehouse_id) order."""
    unique_pairs: dict[tuple[str, str], tuple[Product, Warehouse]] = {}
    for product, warehouse in items:
        key = (str(product.id), str(warehouse.id))
        unique_pairs[key] = (product, warehouse)

    sorted_keys = sorted(unique_pairs.keys())
    locked: dict[tuple[str, str], StockBalance] = {}
    for key in sorted_keys:
        product, warehouse = unique_pairs[key]
        locked[key] = _lock_stock_balance(
            company_code=company_code,
            product=product,
            warehouse=warehouse,
        )
    return locked


UNIT_COST_QUANTUM = Decimal("0.0001")
MONEY_QUANTUM = Decimal("0.01")


def _apply_moving_average_valuation(
    *,
    balance: StockBalance,
    quantity_delta: Decimal,
    incoming_unit_cost: Decimal,
    incoming_total_cost: Decimal | None = None,
) -> tuple[Decimal, Decimal]:
    """Update moving weighted-average cost and total inventory value on a locked balance."""
    if quantity_delta == Decimal("0"):
        return balance.average_unit_cost, Decimal("0.00")

    old_on_hand = balance.quantity_on_hand
    new_on_hand = old_on_hand + quantity_delta

    if quantity_delta > Decimal("0"):
        in_unit = incoming_unit_cost.quantize(UNIT_COST_QUANTUM, rounding=ROUND_HALF_UP)
        if incoming_total_cost is not None:
            in_total = incoming_total_cost.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        else:
            in_total = (quantity_delta * in_unit).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        new_value = (balance.inventory_value + in_total).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
        balance.inventory_value = new_value
        balance.average_unit_cost = (
            (new_value / new_on_hand).quantize(UNIT_COST_QUANTUM, rounding=ROUND_HALF_UP)
            if new_on_hand > Decimal("0")
            else Decimal("0.0000")
        )
        return in_unit, in_total

    qty_out = -quantity_delta
    old_avg = balance.average_unit_cost
    if new_on_hand == Decimal("0"):
        out_total = balance.inventory_value
        balance.inventory_value = Decimal("0.00")
        balance.average_unit_cost = Decimal("0.0000")
    else:
        raw_out = (qty_out * old_avg).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        out_total = min(raw_out, balance.inventory_value)
        balance.inventory_value = (balance.inventory_value - out_total).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
        balance.average_unit_cost = (balance.inventory_value / new_on_hand).quantize(
            UNIT_COST_QUANTUM, rounding=ROUND_HALF_UP
        )
    return old_avg, out_total


def _post_ledger_movement(
    *,
    actor,
    product: Product,
    warehouse: Warehouse,
    transaction_type: str,
    quantity_delta: Decimal,
    reserved_delta: Decimal,
    unit_cost: Decimal | None = None,
    total_cost: Decimal | None = None,
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> tuple[InventoryTransaction, StockBalance]:
    """Append an immutable ledger entry and update StockBalance atomically."""
    if product.company_code != actor.company_code or warehouse.company_code != actor.company_code:
        raise InvalidInventoryOperationError("Cross-company inventory operation is forbidden.")
    if not warehouse.is_active:
        raise InvalidInventoryOperationError("Warehouse is inactive.")
    if not product.is_active and transaction_type in (
        TransactionType.RECEIPT,
        TransactionType.RESERVE,
    ):
        raise InvalidInventoryOperationError("Product is inactive.")
    if quantity_delta == Decimal("0") and reserved_delta == Decimal("0"):
        raise InvalidInventoryOperationError("Ledger movement cannot have zero deltas.")

    with observe_stock_operation(transaction_type), transaction.atomic():
        balance = _lock_stock_balance(
            company_code=actor.company_code,
            product=product,
            warehouse=warehouse,
        )
        new_on_hand = balance.quantity_on_hand + quantity_delta
        new_reserved = balance.quantity_reserved + reserved_delta

        if new_on_hand < Decimal("0"):
            raise InsufficientStockError(
                f"Insufficient on-hand stock for SKU {product.sku} at {warehouse.code}."
            )
        if new_reserved < Decimal("0"):
            raise InvalidInventoryOperationError(
                f"Cannot release more reserved stock than held for SKU {product.sku}."
            )
        if new_on_hand < new_reserved:
            raise InsufficientStockError(
                f"Insufficient available stock for SKU {product.sku} at {warehouse.code}."
            )

        if unit_cost is not None:
            effective_cost = unit_cost
        elif transaction_type == TransactionType.ADJUSTMENT and balance.average_unit_cost > Decimal(
            "0"
        ):
            effective_cost = balance.average_unit_cost
        else:
            effective_cost = product.unit_cost

        ledger_unit_cost, ledger_total_cost = _apply_moving_average_valuation(
            balance=balance,
            quantity_delta=quantity_delta,
            incoming_unit_cost=effective_cost,
            incoming_total_cost=total_cost,
        )
        ledger_tx = InventoryTransaction.objects.create(
            company_code=actor.company_code,
            product=product,
            warehouse=warehouse,
            transaction_type=transaction_type,
            quantity_delta=quantity_delta,
            reserved_delta=reserved_delta,
            unit_cost=ledger_unit_cost,
            total_cost=ledger_total_cost,
            currency=product.currency,
            reference_type=reference_type,
            reference_id=str(reference_id),
            notes=notes[:255],
            created_by=actor,
        )

        balance.quantity_on_hand = new_on_hand
        balance.quantity_reserved = new_reserved
        balance.save(
            update_fields=[
                "quantity_on_hand",
                "quantity_reserved",
                "average_unit_cost",
                "inventory_value",
                "updated_at",
            ]
        )
        return ledger_tx, balance


def create_warehouse(
    *,
    actor,
    code: str,
    name: str,
    location: str = "",
    request: HttpRequest | None = None,
) -> Warehouse:
    """Create a warehouse in the actor's company and record an audit event."""
    with transaction.atomic():
        warehouse = Warehouse.objects.create(
            company_code=actor.company_code,
            code=code.strip().upper(),
            name=name.strip(),
            location=location.strip(),
        )
        record_audit_event(
            action="inventory.warehouse_created",
            target_type="inventory.Warehouse",
            target_id=str(warehouse.id),
            actor=actor,
            after_values={"code": warehouse.code, "name": warehouse.name},
            request=request,
            company_code=actor.company_code,
        )
        return warehouse


def create_product(
    *,
    actor,
    sku: str,
    name: str,
    product_type: str,
    unit_of_measure: str = "EA",
    unit_cost: Decimal = Decimal("0.0000"),
    unit_price: Decimal = Decimal("0.00"),
    reorder_level: Decimal = Decimal("0.0000"),
    request: HttpRequest | None = None,
) -> Product:
    """Create a catalog product using Decimal money/quantities and audit it."""
    currency = getattr(settings, "ERP_BASE_CURRENCY", "USD")
    with transaction.atomic():
        product = Product.objects.create(
            company_code=actor.company_code,
            sku=sku.strip().upper(),
            name=name.strip(),
            product_type=product_type,
            unit_of_measure=unit_of_measure.strip().upper(),
            unit_cost=unit_cost,
            unit_price=unit_price,
            currency=currency,
            reorder_level=reorder_level,
        )
        record_audit_event(
            action="inventory.product_created",
            target_type="inventory.Product",
            target_id=str(product.id),
            actor=actor,
            after_values={
                "sku": product.sku,
                "product_type": product.product_type,
                "unit_cost": str(product.unit_cost),
                "unit_price": str(product.unit_price),
                "currency": product.currency,
            },
            request=request,
            company_code=actor.company_code,
        )
        return product


def update_product(
    *,
    actor,
    product: Product,
    name: str | None = None,
    unit_cost: Decimal | None = None,
    unit_price: Decimal | None = None,
    reorder_level: Decimal | None = None,
    is_active: bool | None = None,
    request: HttpRequest | None = None,
) -> Product:
    """Update product attributes inside a transaction with audit trail."""
    with transaction.atomic():
        locked = Product.objects.select_for_update().get(pk=product.pk)
        before = {
            "name": locked.name,
            "unit_cost": str(locked.unit_cost),
            "unit_price": str(locked.unit_price),
            "reorder_level": str(locked.reorder_level),
            "is_active": locked.is_active,
        }
        changed = []
        if name is not None and name.strip() != locked.name:
            locked.name = name.strip()
            changed.append("name")
        if unit_cost is not None and unit_cost != locked.unit_cost:
            locked.unit_cost = unit_cost
            changed.append("unit_cost")
        if unit_price is not None and unit_price != locked.unit_price:
            locked.unit_price = unit_price
            changed.append("unit_price")
        if reorder_level is not None and reorder_level != locked.reorder_level:
            locked.reorder_level = reorder_level
            changed.append("reorder_level")
        if is_active is not None and is_active != locked.is_active:
            locked.is_active = is_active
            changed.append("is_active")

        if changed:
            changed.append("updated_at")
            locked.save(update_fields=changed)
            record_audit_event(
                action="inventory.product_updated",
                target_type="inventory.Product",
                target_id=str(locked.id),
                actor=actor,
                before_values=before,
                after_values={
                    "name": locked.name,
                    "unit_cost": str(locked.unit_cost),
                    "unit_price": str(locked.unit_price),
                    "reorder_level": str(locked.reorder_level),
                    "is_active": locked.is_active,
                },
                request=request,
                company_code=actor.company_code,
            )
        return locked


def record_stock_receipt(
    *,
    actor,
    product: Product,
    warehouse: Warehouse,
    quantity: Decimal,
    unit_cost: Decimal | None = None,
    total_cost: Decimal | None = None,
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
    request: HttpRequest | None = None,
) -> tuple[InventoryTransaction, StockBalance]:
    """Receive positive stock into a warehouse and record in the ledger."""
    if quantity <= Decimal("0"):
        raise InvalidInventoryOperationError("Receipt quantity must be greater than zero.")

    with transaction.atomic():
        tx, balance = _post_ledger_movement(
            actor=actor,
            product=product,
            warehouse=warehouse,
            transaction_type=TransactionType.RECEIPT,
            quantity_delta=quantity,
            reserved_delta=Decimal("0.0000"),
            unit_cost=unit_cost,
            total_cost=total_cost,
            reference_type=reference_type,
            reference_id=reference_id,
            notes=notes,
        )
        if reference_type not in ("procurement.GoodsReceipt", "manufacturing.WorkOrder"):
            from apps.finance.services import post_inventory_receipt_journal

            post_inventory_receipt_journal(
                actor=actor,
                tx_id=tx.id,
                sku=product.sku,
                warehouse_code=warehouse.code,
                product_type=product.product_type,
                amount=tx.total_cost,
                notes=notes,
                request=request,
            )
        record_audit_event(
            action="inventory.stock_received",
            target_type="inventory.StockBalance",
            target_id=str(balance.id),
            actor=actor,
            after_values={
                "sku": product.sku,
                "warehouse": warehouse.code,
                "quantity": str(quantity),
                "quantity_on_hand": str(balance.quantity_on_hand),
            },
            request=request,
            company_code=actor.company_code,
        )
        return tx, balance


def reserve_stock(
    *,
    actor,
    product: Product,
    warehouse: Warehouse,
    quantity: Decimal,
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> tuple[InventoryTransaction, StockBalance]:
    """Reserve available stock using select_for_update() to prevent overselling."""
    if quantity <= Decimal("0"):
        raise InvalidInventoryOperationError("Reservation quantity must be greater than zero.")

    return _post_ledger_movement(
        actor=actor,
        product=product,
        warehouse=warehouse,
        transaction_type=TransactionType.RESERVE,
        quantity_delta=Decimal("0.0000"),
        reserved_delta=quantity,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes,
    )


def release_reservation(
    *,
    actor,
    product: Product,
    warehouse: Warehouse,
    quantity: Decimal,
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> tuple[InventoryTransaction, StockBalance]:
    """Release previously reserved stock back to available."""
    if quantity <= Decimal("0"):
        raise InvalidInventoryOperationError("Release quantity must be greater than zero.")

    return _post_ledger_movement(
        actor=actor,
        product=product,
        warehouse=warehouse,
        transaction_type=TransactionType.RELEASE,
        quantity_delta=Decimal("0.0000"),
        reserved_delta=-quantity,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes,
    )


def issue_stock(
    *,
    actor,
    product: Product,
    warehouse: Warehouse,
    quantity: Decimal,
    from_reserved: bool = False,
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> tuple[InventoryTransaction, StockBalance]:
    """Issue stock from warehouse (either unreserved available or reserved allocation)."""
    if quantity <= Decimal("0"):
        raise InvalidInventoryOperationError("Issue quantity must be greater than zero.")

    if from_reserved:
        tx_type = TransactionType.ISSUE_RESERVED
        reserved_delta = -quantity
    else:
        tx_type = TransactionType.ISSUE
        reserved_delta = Decimal("0.0000")

    with transaction.atomic():
        tx, balance = _post_ledger_movement(
            actor=actor,
            product=product,
            warehouse=warehouse,
            transaction_type=tx_type,
            quantity_delta=-quantity,
            reserved_delta=reserved_delta,
            reference_type=reference_type,
            reference_id=reference_id,
            notes=notes,
        )
        if reference_type not in ("sales.SalesOrder", "manufacturing.WorkOrder"):
            from apps.finance.services import post_inventory_adjustment_journal

            post_inventory_adjustment_journal(
                actor=actor,
                tx_id=tx.id,
                sku=product.sku,
                warehouse_code=warehouse.code,
                product_type=product.product_type,
                quantity_delta=-quantity,
                amount=tx.total_cost,
                notes=notes or "Direct inventory issue",
            )
        return tx, balance


def _post_batch_movements(
    *,
    actor,
    items: list[tuple[Product, Warehouse, Decimal]],
    transaction_type: str,
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> list[tuple[InventoryTransaction, StockBalance]]:
    """Apply multi-item ledger movements with deterministic sorted row locking."""
    if not items:
        raise InvalidInventoryOperationError("At least one inventory item is required.")

    for product, warehouse, quantity in items:
        if quantity <= Decimal("0"):
            raise InvalidInventoryOperationError("Quantity must be greater than zero.")
        if (
            product.company_code != actor.company_code
            or warehouse.company_code != actor.company_code
        ):
            raise InvalidInventoryOperationError("Cross-company inventory operation is forbidden.")
        if not warehouse.is_active:
            raise InvalidInventoryOperationError("Warehouse is inactive.")
        if not product.is_active and transaction_type == TransactionType.RESERVE:
            raise InvalidInventoryOperationError("Product is inactive.")

    with observe_stock_operation(f"batch_{transaction_type}"), transaction.atomic():
        locked_balances = _lock_stock_balances_for_items(
            company_code=actor.company_code,
            items=[(p, w) for p, w, _ in items],
        )

        results: list[tuple[InventoryTransaction, StockBalance]] = []
        for product, warehouse, quantity in items:
            key = (str(product.id), str(warehouse.id))
            balance = locked_balances[key]

            if transaction_type == TransactionType.RESERVE:
                qty_delta = Decimal("0.0000")
                res_delta = quantity
            elif transaction_type == TransactionType.RELEASE:
                qty_delta = Decimal("0.0000")
                res_delta = -quantity
            elif transaction_type == TransactionType.ISSUE_RESERVED:
                qty_delta = -quantity
                res_delta = -quantity
            else:
                raise InvalidInventoryOperationError("Unsupported batch transaction type.")

            new_on_hand = balance.quantity_on_hand + qty_delta
            new_reserved = balance.quantity_reserved + res_delta

            if new_on_hand < Decimal("0"):
                raise InsufficientStockError(
                    f"Insufficient on-hand stock for SKU {product.sku} at {warehouse.code}."
                )
            if new_reserved < Decimal("0"):
                raise InvalidInventoryOperationError(
                    f"Cannot release more reserved stock than held for SKU {product.sku}."
                )
            if new_on_hand < new_reserved:
                raise InsufficientStockError(
                    f"Insufficient available stock for SKU {product.sku} at {warehouse.code}."
                )

            ledger_unit_cost, ledger_total_cost = _apply_moving_average_valuation(
                balance=balance,
                quantity_delta=qty_delta,
                incoming_unit_cost=balance.average_unit_cost or product.unit_cost,
            )
            ledger_tx = InventoryTransaction.objects.create(
                company_code=actor.company_code,
                product=product,
                warehouse=warehouse,
                transaction_type=transaction_type,
                quantity_delta=qty_delta,
                reserved_delta=res_delta,
                unit_cost=ledger_unit_cost,
                total_cost=ledger_total_cost,
                currency=product.currency,
                reference_type=reference_type,
                reference_id=str(reference_id),
                notes=notes[:255],
                created_by=actor,
            )
            balance.quantity_on_hand = new_on_hand
            balance.quantity_reserved = new_reserved
            balance.save(
                update_fields=[
                    "quantity_on_hand",
                    "quantity_reserved",
                    "average_unit_cost",
                    "inventory_value",
                    "updated_at",
                ]
            )
            results.append((ledger_tx, balance))

        return results


def reserve_stock_batch(
    *,
    actor,
    items: list[tuple[Product, Warehouse, Decimal]],
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> list[tuple[InventoryTransaction, StockBalance]]:
    """Atomically reserve multiple items, locking stock rows in deterministic order."""
    return _post_batch_movements(
        actor=actor,
        items=items,
        transaction_type=TransactionType.RESERVE,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes,
    )


def release_reservation_batch(
    *,
    actor,
    items: list[tuple[Product, Warehouse, Decimal]],
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> list[tuple[InventoryTransaction, StockBalance]]:
    """Atomically release reservations across multiple items in deterministic lock order."""
    return _post_batch_movements(
        actor=actor,
        items=items,
        transaction_type=TransactionType.RELEASE,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes,
    )


def issue_reserved_stock_batch(
    *,
    actor,
    items: list[tuple[Product, Warehouse, Decimal]],
    reference_type: str = "",
    reference_id: str = "",
    notes: str = "",
) -> list[tuple[InventoryTransaction, StockBalance]]:
    """Atomically issue reserved stock across multiple items in deterministic lock order."""
    return _post_batch_movements(
        actor=actor,
        items=items,
        transaction_type=TransactionType.ISSUE_RESERVED,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes,
    )


def adjust_stock(
    *,
    actor,
    product: Product,
    warehouse: Warehouse,
    quantity_delta: Decimal,
    notes: str,
    request: HttpRequest | None = None,
) -> tuple[InventoryTransaction, StockBalance]:
    """Perform an audited cycle-count or shrinkage stock adjustment."""
    if quantity_delta == Decimal("0"):
        raise InvalidInventoryOperationError("Adjustment delta must be non-zero.")
    if not notes or not notes.strip():
        raise InvalidInventoryOperationError("Adjustment reason notes are required.")

    with transaction.atomic():
        existing = StockBalance.objects.filter(
            company_code=actor.company_code,
            product=product,
            warehouse=warehouse,
        ).first()
        before_on_hand = existing.quantity_on_hand if existing else Decimal("0.0000")
        before_available = existing.quantity_available if existing else Decimal("0.0000")

        tx, balance = _post_ledger_movement(
            actor=actor,
            product=product,
            warehouse=warehouse,
            transaction_type=TransactionType.ADJUSTMENT,
            quantity_delta=quantity_delta,
            reserved_delta=Decimal("0.0000"),
            reference_type="inventory.Adjustment",
            notes=notes.strip(),
        )
        from apps.finance.services import post_inventory_adjustment_journal

        post_inventory_adjustment_journal(
            actor=actor,
            tx_id=tx.id,
            sku=product.sku,
            warehouse_code=warehouse.code,
            product_type=product.product_type,
            quantity_delta=quantity_delta,
            amount=tx.total_cost,
            notes=notes.strip(),
            request=request,
        )
        record_audit_event(
            action="inventory.stock_adjusted",
            target_type="inventory.StockBalance",
            target_id=str(balance.id),
            actor=actor,
            before_values={
                "sku": product.sku,
                "warehouse": warehouse.code,
                "quantity_on_hand": str(before_on_hand),
                "quantity_available": str(before_available),
            },
            after_values={
                "sku": product.sku,
                "warehouse": warehouse.code,
                "quantity_delta": str(quantity_delta),
                "quantity_on_hand": str(balance.quantity_on_hand),
                "quantity_available": str(balance.quantity_available),
                "notes": notes.strip(),
            },
            request=request,
            company_code=actor.company_code,
        )
        return tx, balance
