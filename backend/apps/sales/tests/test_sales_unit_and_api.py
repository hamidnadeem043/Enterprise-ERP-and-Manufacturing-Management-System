"""Unit, state machine, price snapshot, idempotency, RBAC, and IDOR tests for sales."""
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog
from apps.inventory.models import ProductType, StockBalance
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.sales.models import Customer, SalesOrder, SalesOrderStatus
from apps.sales.services import (
    InvalidOrderTransitionError,
    cancel_sales_order,
    create_customer,
    dispatch_sales_order,
    reserve_sales_order,
)

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture
def sales_setup(db):
    users = {
        role: User.objects.create_user(
            username=f"sales_{role}",
            email=f"sales_{role}@apex-erp.test",
            full_name=f"Sales {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
        for role in UserRole.values
    }
    sales_peer = User.objects.create_user(
        username="sales_peer",
        email="sales_peer@apex-erp.test",
        full_name="Peer Sales Rep",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
    )
    wh_user = users[UserRole.WAREHOUSE]
    wh = create_warehouse(actor=wh_user, code="WH-SALES", name="Finished Goods Warehouse")
    chair = create_product(
        actor=wh_user,
        sku="OAK-DINING-CHAIR",
        name="Solid Oak Dining Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("85.0000"),
        unit_price=Decimal("199.95"),
    )
    table = create_product(
        actor=wh_user,
        sku="OAK-DINING-TABLE",
        name="Solid Oak Dining Table",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("310.0000"),
        unit_price=Decimal("649.50"),
    )
    record_stock_receipt(actor=wh_user, product=chair, warehouse=wh, quantity=Decimal("20.0000"))
    record_stock_receipt(actor=wh_user, product=table, warehouse=wh, quantity=Decimal("10.0000"))

    customer = create_customer(
        actor=users[UserRole.SALES],
        code="CUST-001",
        name="Nordic Living Retailers",
        email="purchasing@nordicliving.test",
    )
    return {
        "users": users,
        "sales_peer": sales_peer,
        "warehouse": wh,
        "chair": chair,
        "table": table,
        "customer": customer,
    }


@pytest.mark.django_db
def test_price_snapshot_decimal_rounding_and_idempotency(sales_setup):
    sales_user = sales_setup["users"][UserRole.SALES]
    wh = sales_setup["warehouse"]
    chair = sales_setup["chair"]
    customer = sales_setup["customer"]

    client = APIClient()
    client.force_authenticate(user=sales_user)

    payload = {
        "customer_id": str(customer.id),
        "warehouse_id": str(wh.id),
        "auto_reserve": True,
        "lines": [{"product_id": str(chair.id), "quantity": "3.5000"}],
    }

    # Missing Idempotency-Key fails cleanly with 400.
    missing = client.post("/api/v1/sales/orders/", payload, format="json")
    assert missing.status_code == 400

    # Valid creation snapshots price (199.95 * 3.5 = 699.825 -> ROUND_HALF_UP = 699.83).
    created = client.post(
        "/api/v1/sales/orders/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="ord-key-001",
    )
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == SalesOrderStatus.RESERVED
    assert body["currency"] == "USD"
    assert body["subtotal_amount"] == "699.83"
    assert body["total_amount"] == "699.83"
    assert body["lines"][0]["unit_price_snapshot"] == "199.95"
    assert body["lines"][0]["currency"] == "USD"
    assert body["lines"][0]["line_total"] == "699.83"

    # Raising catalog price later does NOT alter the snapshotted order price.
    chair.unit_price = Decimal("299.00")
    chair.save(update_fields=["unit_price"])
    fetched = client.get(f"/api/v1/sales/orders/{body['id']}/")
    assert fetched.status_code == 200
    assert fetched.json()["lines"][0]["unit_price_snapshot"] == "199.95"
    assert fetched.json()["total_amount"] == "699.83"

    # Retry with same Idempotency-Key & payload returns original order without duplicating.
    replay = client.post(
        "/api/v1/sales/orders/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="ord-key-001",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == body["id"]
    assert SalesOrder.objects.count() == 1
    assert (
        StockBalance.objects.get(product=chair, warehouse=wh).quantity_reserved
        == Decimal("3.5000")
    )

    # Same Idempotency-Key with different payload returns 409 Conflict.
    conflict_payload = {
        **payload,
        "lines": [{"product_id": str(chair.id), "quantity": "4.0000"}],
    }
    conflict = client.post(
        "/api/v1/sales/orders/",
        conflict_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="ord-key-001",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"


@pytest.mark.django_db
def test_sales_order_state_machine_cancel_and_dispatch_audit(sales_setup):
    sales_user = sales_setup["users"][UserRole.SALES]
    wh_user = sales_setup["users"][UserRole.WAREHOUSE]
    wh = sales_setup["warehouse"]
    chair = sales_setup["chair"]
    customer = sales_setup["customer"]

    client = APIClient()
    client.force_authenticate(user=sales_user)

    # Create as DRAFT (auto_reserve=False).
    draft_resp = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": str(customer.id),
            "warehouse_id": str(wh.id),
            "auto_reserve": False,
            "lines": [{"product_id": str(chair.id), "quantity": "5.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="ord-draft-001",
    )
    assert draft_resp.status_code == 201
    order_id = draft_resp.json()["id"]
    order = SalesOrder.objects.get(id=order_id)
    assert order.status == SalesOrderStatus.DRAFT

    # Cannot dispatch a DRAFT order.
    with pytest.raises(InvalidOrderTransitionError):
        dispatch_sales_order(actor=wh_user, order=order)

    # Reserve DRAFT -> RESERVED.
    res_resp = client.post(f"/api/v1/sales/orders/{order_id}/reserve/")
    assert res_resp.status_code == 200
    assert res_resp.json()["status"] == SalesOrderStatus.RESERVED
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_reserved == Decimal("5")

    # Cannot reserve again once RESERVED.
    with pytest.raises(InvalidOrderTransitionError):
        reserve_sales_order(actor=sales_user, order=order)

    # Cancel RESERVED -> CANCELLED releases reservation atomically and writes audit log.
    cancel_resp = client.post(
        f"/api/v1/sales/orders/{order_id}/cancel/",
        {"reason": "Customer postponed delivery"},
        format="json",
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == SalesOrderStatus.CANCELLED
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_reserved == Decimal("0")
    assert AuditLog.objects.filter(
        action="sales.order_cancelled",
        target_id=order_id,
    ).exists()

    # Cannot dispatch or re-reserve a CANCELLED order.
    order.refresh_from_db()
    with pytest.raises(InvalidOrderTransitionError):
        dispatch_sales_order(actor=wh_user, order=order)

    # Full RESERVED -> DISPATCHED flow issues reserved stock and writes audit log.
    order2_resp = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": str(customer.id),
            "warehouse_id": str(wh.id),
            "auto_reserve": True,
            "lines": [{"product_id": str(chair.id), "quantity": "4.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="ord-dispatch-001",
    )
    assert order2_resp.status_code == 201
    order2_id = order2_resp.json()["id"]

    # Sales rep cannot dispatch; warehouse can.
    assert client.post(f"/api/v1/sales/orders/{order2_id}/dispatch/").status_code == 403

    client.force_authenticate(user=wh_user)
    disp_resp = client.post(f"/api/v1/sales/orders/{order2_id}/dispatch/")
    assert disp_resp.status_code == 200
    assert disp_resp.json()["status"] == SalesOrderStatus.DISPATCHED
    bal = StockBalance.objects.get(product=chair, warehouse=wh)
    assert bal.quantity_on_hand == Decimal("16.0000")
    assert bal.quantity_reserved == Decimal("0.0000")
    assert AuditLog.objects.filter(action="sales.order_dispatched", target_id=order2_id).exists()

    # Dispatched order cannot be cancelled.
    order2 = SalesOrder.objects.get(id=order2_id)
    with pytest.raises(InvalidOrderTransitionError):
        cancel_sales_order(actor=sales_user, order=order2)


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_sales_role_matrix_and_idor(sales_setup, role):
    users = sales_setup["users"]
    peer = sales_setup["sales_peer"]
    wh = sales_setup["warehouse"]
    chair = sales_setup["chair"]
    customer = sales_setup["customer"]

    # Create an order owned by sales_peer.
    peer_client = APIClient()
    peer_client.force_authenticate(user=peer)
    peer_resp = peer_client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": str(customer.id),
            "warehouse_id": str(wh.id),
            "auto_reserve": True,
            "lines": [{"product_id": str(chair.id), "quantity": "1.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="peer-order-1",
    )
    assert peer_resp.status_code == 201
    peer_order_id = peer_resp.json()["id"]

    client = APIClient()
    assert client.get("/api/v1/sales/orders/").status_code == 401

    client.force_authenticate(user=users[role])

    # Customer list access.
    cust_list_code = client.get("/api/v1/sales/customers/").status_code
    assert cust_list_code == (
        200
        if role in (UserRole.SALES, UserRole.FINANCE, UserRole.MANAGER, UserRole.ADMIN)
        else 403
    )

    # Order list access.
    ord_list = client.get("/api/v1/sales/orders/")
    can_read_orders = role in (
        UserRole.SALES,
        UserRole.WAREHOUSE,
        UserRole.FINANCE,
        UserRole.MANAGER,
        UserRole.ADMIN,
    )
    assert ord_list.status_code == (200 if can_read_orders else 403)
    if role == UserRole.SALES:
        # Sales rep sees only own orders (peer order excluded).
        assert all(o["id"] != peer_order_id for o in ord_list.json()["results"])

    # Object-level IDOR on peer's order detail:
    # - sales rep -> 403 (cannot read another rep's order)
    # - procurement/production -> 403
    # - warehouse/finance/manager/admin -> 200
    detail_status = client.get(f"/api/v1/sales/orders/{peer_order_id}/").status_code
    if role in (UserRole.WAREHOUSE, UserRole.FINANCE, UserRole.MANAGER, UserRole.ADMIN):
        assert detail_status == 200
    else:
        assert detail_status == 403

    # Sales rep cannot cancel peer's order (403 IDOR blocked).
    if role == UserRole.SALES:
        assert client.post(f"/api/v1/sales/orders/{peer_order_id}/cancel/").status_code == 403


@pytest.mark.django_db
def test_cross_company_sales_idor_blocked(sales_setup):
    wh = sales_setup["warehouse"]
    chair = sales_setup["chair"]
    customer = sales_setup["customer"]

    other_admin = User.objects.create_user(
        username="other_sales_admin",
        email="other_sales@other-co.test",
        full_name="Other Sales Admin",
        password=STRONG_PASSWORD,
        role=UserRole.ADMIN,
        company_code="OTHER_CO",
    )
    other_cust = Customer.objects.create(
        company_code="OTHER_CO",
        code="EXT-C1",
        name="External Customer",
        created_by=other_admin,
    )

    client = APIClient()
    client.force_authenticate(user=other_admin)
    assert client.get(f"/api/v1/sales/customers/{customer.id}/").status_code == 404
    assert client.get(f"/api/v1/sales/customers/{other_cust.id}/").status_code == 200
    assert (
        client.post(
            "/api/v1/sales/orders/",
            {
                "customer_id": str(customer.id),
                "warehouse_id": str(wh.id),
                "lines": [{"product_id": str(chair.id), "quantity": "1.0000"}],
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="cross-co-1",
        ).status_code
        == 400
    )


@pytest.mark.django_db
def test_backward_compatible_optional_priority_field(sales_setup):
    """Older /api/v1 clients omitting priority still succeed and default to 'standard'."""
    sales_user = sales_setup["users"][UserRole.SALES]
    wh = sales_setup["warehouse"]
    chair = sales_setup["chair"]
    customer = sales_setup["customer"]

    client = APIClient()
    client.force_authenticate(user=sales_user)

    # Legacy client payload (no priority field sent)
    legacy_resp = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": str(customer.id),
            "warehouse_id": str(wh.id),
            "lines": [{"product_id": str(chair.id), "quantity": "1.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="k1",
    )
    assert legacy_resp.status_code == 201
    assert legacy_resp.json()["priority"] == "standard"

    # New client payload using optional expedited priority
    new_resp = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": str(customer.id),
            "warehouse_id": str(wh.id),
            "priority": "expedited",
            "lines": [{"product_id": str(chair.id), "quantity": "1.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="k2",
    )
    assert new_resp.status_code == 201
    assert new_resp.json()["priority"] == "expedited"

    # Invalid priority value rejected cleanly
    bad_resp = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": str(customer.id),
            "warehouse_id": str(wh.id),
            "priority": "super_rush",
            "lines": [{"product_id": str(chair.id), "quantity": "1.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="k3",
    )
    assert bad_resp.status_code == 400
    assert bad_resp.json()["error"]["code"] == "validation_error"
