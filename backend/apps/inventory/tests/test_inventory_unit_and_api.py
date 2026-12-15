"""Unit, RBAC, IDOR, ledger consistency, and rollback tests for inventory."""
from decimal import Decimal

from django.db import transaction
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog
from apps.inventory.models import (
    InventoryTransaction,
    LedgerImmutabilityError,
    Product,
    ProductType,
    StockBalance,
    TransactionType,
    Warehouse,
)
from apps.inventory.selectors import derive_stock_from_ledger
from apps.inventory.services import (
    InsufficientStockError,
    InvalidInventoryOperationError,
    adjust_stock,
    create_product,
    create_warehouse,
    issue_stock,
    record_stock_receipt,
    release_reservation,
    reserve_stock,
)

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture
def role_users(db):
    users = {}
    for role in UserRole.values:
        users[role] = User.objects.create_user(
            username=f"inv_{role}",
            email=f"inv_{role}@apex-erp.test",
            full_name=f"Inv {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
    return users


@pytest.fixture
def warehouse_and_product(role_users):
    wh_user = role_users[UserRole.WAREHOUSE]
    wh = create_warehouse(actor=wh_user, code="WH-MAIN", name="Main Timber Yard")
    prod = create_product(
        actor=wh_user,
        sku="OAK-PLANK-8FT",
        name="Kiln-Dried White Oak Plank 8ft",
        product_type=ProductType.RAW_MATERIAL,
        unit_of_measure="EA",
        unit_cost=Decimal("24.5000"),
        unit_price=Decimal("40.00"),
        reorder_level=Decimal("10.0000"),
    )
    return wh_user, wh, prod


@pytest.mark.django_db
def test_ledger_consistency_across_receipt_reserve_release_issue_adjust(warehouse_and_product):
    actor, wh, prod = warehouse_and_product

    _, bal = record_stock_receipt(
        actor=actor,
        product=prod,
        warehouse=wh,
        quantity=Decimal("25.0000"),
        notes="Initial timber delivery",
    )
    assert bal.quantity_on_hand == Decimal("25.0000")
    assert bal.quantity_available == Decimal("25.0000")

    _, bal = reserve_stock(
        actor=actor,
        product=prod,
        warehouse=wh,
        quantity=Decimal("10.0000"),
        reference_type="sales.Order",
        reference_id="SO-1001",
    )
    assert bal.quantity_reserved == Decimal("10.0000")
    assert bal.quantity_available == Decimal("15.0000")

    _, bal = release_reservation(
        actor=actor,
        product=prod,
        warehouse=wh,
        quantity=Decimal("4.0000"),
    )
    assert bal.quantity_reserved == Decimal("6.0000")
    assert bal.quantity_available == Decimal("19.0000")

    _, bal = issue_stock(
        actor=actor,
        product=prod,
        warehouse=wh,
        quantity=Decimal("6.0000"),
        from_reserved=True,
    )
    assert bal.quantity_on_hand == Decimal("19.0000")
    assert bal.quantity_reserved == Decimal("0.0000")

    _, bal = issue_stock(
        actor=actor,
        product=prod,
        warehouse=wh,
        quantity=Decimal("5.0000"),
        from_reserved=False,
    )
    assert bal.quantity_on_hand == Decimal("14.0000")

    _, bal = adjust_stock(
        actor=actor,
        product=prod,
        warehouse=wh,
        quantity_delta=Decimal("-2.0000"),
        notes="Cycle count shrinkage",
    )
    assert bal.quantity_on_hand == Decimal("12.0000")
    assert AuditLog.objects.filter(
        action="inventory.stock_adjusted",
        target_id=str(bal.id),
    ).exists()

    derived = derive_stock_from_ledger(
        company_code="DEFAULT",
        product_id=prod.id,
        warehouse_id=wh.id,
    )
    assert derived["quantity_on_hand"] == bal.quantity_on_hand
    assert derived["quantity_reserved"] == bal.quantity_reserved
    assert derived["quantity_available"] == bal.quantity_available


@pytest.mark.django_db
def test_inventory_transaction_is_append_only(warehouse_and_product):
    actor, wh, prod = warehouse_and_product
    tx, _ = record_stock_receipt(actor=actor, product=prod, warehouse=wh, quantity=Decimal("5"))

    tx.notes = "tampered"
    with pytest.raises(LedgerImmutabilityError):
        tx.save()
    with pytest.raises(LedgerImmutabilityError):
        tx.delete()
    with pytest.raises(LedgerImmutabilityError):
        InventoryTransaction.objects.filter(id=tx.id).update(quantity_delta=Decimal("999"))
    with pytest.raises(LedgerImmutabilityError):
        InventoryTransaction.objects.filter(id=tx.id).delete()


@pytest.mark.django_db
def test_failed_multi_step_operation_rolls_back_atomically(warehouse_and_product):
    actor, wh, prod = warehouse_and_product
    record_stock_receipt(actor=actor, product=prod, warehouse=wh, quantity=Decimal("10"))
    initial_tx_count = InventoryTransaction.objects.count()

    with pytest.raises(InsufficientStockError):
        with transaction.atomic():
            reserve_stock(actor=actor, product=prod, warehouse=wh, quantity=Decimal("4"))
            # Second step requests too much -> entire atomic block must roll back.
            reserve_stock(actor=actor, product=prod, warehouse=wh, quantity=Decimal("7"))

    bal = StockBalance.objects.get(product=prod, warehouse=wh)
    assert bal.quantity_reserved == Decimal("0.0000")
    assert bal.quantity_available == Decimal("10.0000")
    assert InventoryTransaction.objects.count() == initial_tx_count


@pytest.mark.django_db
def test_invalid_quantities_and_negative_stock_rejected(warehouse_and_product):
    actor, wh, prod = warehouse_and_product
    record_stock_receipt(actor=actor, product=prod, warehouse=wh, quantity=Decimal("5"))

    with pytest.raises(InvalidInventoryOperationError):
        record_stock_receipt(actor=actor, product=prod, warehouse=wh, quantity=Decimal("0"))
    with pytest.raises(InsufficientStockError):
        reserve_stock(actor=actor, product=prod, warehouse=wh, quantity=Decimal("6"))
    with pytest.raises(InvalidInventoryOperationError):
        release_reservation(actor=actor, product=prod, warehouse=wh, quantity=Decimal("1"))
    with pytest.raises(InsufficientStockError):
        adjust_stock(
            actor=actor,
            product=prod,
            warehouse=wh,
            quantity_delta=Decimal("-6"),
            notes="Too large shrinkage",
        )


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_inventory_role_matrix(role_users, warehouse_and_product, role):
    _, wh, prod = warehouse_and_product
    client = APIClient()

    # Unauthenticated must fail.
    assert client.get("/api/v1/inventory/products/").status_code == 401

    client.force_authenticate(user=role_users[role])

    # Read endpoints allowed for all authenticated operational roles.
    assert client.get("/api/v1/inventory/warehouses/").status_code == 200
    assert client.get("/api/v1/inventory/products/").status_code == 200
    assert client.get("/api/v1/inventory/stock/").status_code == 200
    assert client.get("/api/v1/inventory/transactions/").status_code == 200

    can_write = role in (UserRole.WAREHOUSE, UserRole.MANAGER, UserRole.ADMIN)

    wh_resp = client.post(
        "/api/v1/inventory/warehouses/",
        {"code": f"WH-{role.upper()}", "name": "Temp Warehouse"},
        format="json",
    )
    assert wh_resp.status_code == (201 if can_write else 403)

    prod_resp = client.post(
        "/api/v1/inventory/products/",
        {
            "sku": f"SKU-{role.upper()}",
            "name": "Test Item",
            "product_type": ProductType.COMPONENT,
            "unit_cost": "5.2500",
            "unit_price": "12.00",
        },
        format="json",
    )
    assert prod_resp.status_code == (201 if can_write else 403)

    rcpt_resp = client.post(
        "/api/v1/inventory/receipts/",
        {"product_id": str(prod.id), "warehouse_id": str(wh.id), "quantity": "2.0000"},
        format="json",
    )
    assert rcpt_resp.status_code == (201 if can_write else 403)

    adj_resp = client.post(
        "/api/v1/inventory/adjustments/",
        {
            "product_id": str(prod.id),
            "warehouse_id": str(wh.id),
            "quantity_delta": "1.0000",
            "notes": "Cycle count correction",
        },
        format="json",
    )
    assert adj_resp.status_code == (201 if can_write else 403)


@pytest.mark.django_db
def test_inventory_company_idor_isolation(role_users, warehouse_and_product):
    _, wh, prod = warehouse_and_product
    other_admin = User.objects.create_user(
        username="other_wh_admin",
        email="other_wh@other-co.test",
        full_name="Other Co Admin",
        password=STRONG_PASSWORD,
        role=UserRole.ADMIN,
        company_code="OTHER_CO",
    )
    other_wh = Warehouse.objects.create(company_code="OTHER_CO", code="WH-EXT", name="External")
    other_prod = Product.objects.create(
        company_code="OTHER_CO",
        sku="EXT-SKU",
        name="External Item",
        product_type=ProductType.FINISHED_GOOD,
    )

    client = APIClient()
    client.force_authenticate(user=other_admin)

    # Other company admin cannot access DEFAULT company's products or warehouses.
    assert client.get(f"/api/v1/inventory/products/{prod.id}/").status_code == 404
    assert client.get(f"/api/v1/inventory/warehouses/{wh.id}/").status_code == 404
    assert (
        client.post(
            "/api/v1/inventory/receipts/",
            {"product_id": str(prod.id), "warehouse_id": str(wh.id), "quantity": "5.0000"},
            format="json",
        ).status_code
        == 404
    )

    # Own company succeeds.
    assert client.get(f"/api/v1/inventory/products/{other_prod.id}/").status_code == 200
    assert client.get(f"/api/v1/inventory/warehouses/{other_wh.id}/").status_code == 200


@pytest.mark.django_db
def test_product_update_duplicates_inactive_guards_and_reorder_selector(
    role_users, warehouse_and_product
):
    from apps.inventory.selectors import list_below_reorder_level

    wh_user, wh, prod = warehouse_and_product
    client = APIClient()

    # Non-write role cannot PATCH product.
    client.force_authenticate(user=role_users[UserRole.SALES])
    assert (
        client.patch(
            f"/api/v1/inventory/products/{prod.id}/",
            {"unit_price": "45.00"},
            format="json",
        ).status_code
        == 403
    )

    # Warehouse role can PATCH product and audits change.
    client.force_authenticate(user=wh_user)
    patch_resp = client.patch(
        f"/api/v1/inventory/products/{prod.id}/",
        {
            "name": "White Oak Plank 8ft (Select)",
            "unit_cost": "25.0000",
            "unit_price": "45.00",
            "reorder_level": "15.0000",
        },
        format="json",
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["unit_price"] == "45.00"
    assert AuditLog.objects.filter(
        action="inventory.product_updated",
        target_id=str(prod.id),
    ).exists()

    # Duplicate SKU / warehouse code returns 400.
    assert (
        client.post(
            "/api/v1/inventory/warehouses/",
            {"code": "WH-MAIN", "name": "Dup"},
            format="json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/inventory/products/",
            {"sku": "OAK-PLANK-8FT", "name": "Dup", "product_type": ProductType.RAW_MATERIAL},
            format="json",
        ).status_code
        == 400
    )

    # Below reorder level selector.
    record_stock_receipt(actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("10.0000"))
    low_ids = list(
        list_below_reorder_level(company_code="DEFAULT").values_list("product_id", flat=True)
    )
    assert low_ids == [prod.id]

    # Inactive product and cross-company checks.
    prod.is_active = False
    prod.save(update_fields=["is_active"])
    with pytest.raises(InvalidInventoryOperationError):
        reserve_stock(actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("1.0000"))

    other_wh = Warehouse.objects.create(company_code="OTHER_CO", code="WH-X", name="Other")
    with pytest.raises(InvalidInventoryOperationError):
        record_stock_receipt(
            actor=wh_user, product=prod, warehouse=other_wh, quantity=Decimal("1.0000")
        )

    wh.is_active = False
    wh.save(update_fields=["is_active"])
    with pytest.raises(InvalidInventoryOperationError):
        record_stock_receipt(actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("1.0000"))


@pytest.mark.django_db
def test_moving_weighted_average_cost_across_receipts_and_issues_with_rounding(
    warehouse_and_product,
):
    """Moving weighted-average updates deterministically across varied receipt costs and issues."""
    wh_user, wh, prod = warehouse_and_product

    # Receipt 1: 2 units @ 10.0000 = $20.00 -> avg = 10.0000
    tx1, bal = record_stock_receipt(
        actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("2.0000"),
        unit_cost=Decimal("10.0000"),
    )
    assert tx1.total_cost == Decimal("20.00")
    assert bal.inventory_value == Decimal("20.00")
    assert bal.average_unit_cost == Decimal("10.0000")

    # Receipt 2: 1 unit @ 11.0000 = $11.00 -> total 3 units, value $31.00 -> avg = 10.3333
    tx2, bal = record_stock_receipt(
        actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("1.0000"),
        unit_cost=Decimal("11.0000"),
    )
    assert tx2.total_cost == Decimal("11.00")
    assert bal.inventory_value == Decimal("31.00")
    assert bal.average_unit_cost == Decimal("10.3333")

    # Issue 1 unit at avg 10.3333 -> $10.33 out, remaining 2 units, value $20.67 -> avg = 10.3350
    tx3, bal = issue_stock(
        actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("1.0000"),
        notes="Partial issue 1",
    )
    assert tx3.unit_cost == Decimal("10.3333")
    assert tx3.total_cost == Decimal("10.33")
    assert bal.inventory_value == Decimal("20.67")
    assert bal.average_unit_cost == Decimal("10.3350")

    # Receipt 3: 3 units @ 12.1255 (3 * 12.1255 = 36.3765 -> $36.38) -> 5 units, value $57.05
    tx4, bal = record_stock_receipt(
        actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("3.0000"),
        unit_cost=Decimal("12.1255"),
    )
    assert tx4.total_cost == Decimal("36.38")
    assert bal.inventory_value == Decimal("57.05")
    assert bal.average_unit_cost == Decimal("11.4100")

    # Issue all remaining 5 units -> clears residual value to exact 0.00 & avg 0.0000.
    tx5, bal = issue_stock(
        actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("5.0000"),
        notes="Full clear",
    )
    assert tx5.total_cost == Decimal("57.05")
    assert bal.inventory_value == Decimal("0.00")
    assert bal.average_unit_cost == Decimal("0.0000")


@pytest.mark.django_db
def test_inventory_selectors_filter_parameters(warehouse_and_product):
    """Exercise filter branches across products, stock, and inventory transactions."""
    wh_user, wh, prod = warehouse_and_product
    record_stock_receipt(actor=wh_user, product=prod, warehouse=wh, quantity=Decimal("4.0000"))

    client = APIClient()
    client.force_authenticate(user=wh_user)

    prods = client.get(f"/api/v1/inventory/products/?product_type={ProductType.RAW_MATERIAL}")
    assert prods.status_code == 200
    assert len(prods.json()["results"]) == 1

    stock = client.get(
        f"/api/v1/inventory/stock/?product_id={prod.id}&warehouse_id={wh.id}"
    )
    assert stock.status_code == 200
    assert len(stock.json()["results"]) == 1

    txs = client.get(
        f"/api/v1/inventory/transactions/?product_id={prod.id}"
        f"&warehouse_id={wh.id}&transaction_type={TransactionType.RECEIPT}"
    )
    assert txs.status_code == 200
    assert len(txs.json()["results"]) == 1
