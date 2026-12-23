"""Role matrix, cross-company isolation, redaction, query-count, search & throttle tests."""
import calendar
from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.services import record_audit_event
from apps.finance.permissions import FINANCE_READ_ROLES
from apps.finance.services import (
    create_accounting_period,
    create_invoice_from_sales_order,
    ensure_default_chart_of_accounts,
)
from apps.inventory.models import ProductType
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.manufacturing.permissions import MANUFACTURING_READ_ROLES
from apps.manufacturing.services import create_bom, create_work_order
from apps.procurement.permissions import PO_READ_ROLES, REQUISITION_READ_ROLES
from apps.procurement.services import (
    create_purchase_order,
    create_purchase_requisition,
    create_supplier,
    submit_requisition,
)
from apps.sales.models import SalesOrder
from apps.sales.permissions import SALES_ORDER_READ_ROLES
from apps.sales.services import create_customer, create_sales_order, dispatch_sales_order

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def step2_matrix_data(db):
    users = {
        role: User.objects.create_user(
            username=f"s2_{role}",
            email=f"s2_{role}@apex-erp.test",
            full_name=f"Step2 {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
        for role in UserRole.values
    }
    peer_sales = User.objects.create_user(
        username="s2_sales_peer",
        email="s2_sales_peer@apex-erp.test",
        full_name="Peer Sales Rep",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
    )

    ensure_default_chart_of_accounts(company_code="DEFAULT")
    today = timezone.localdate()
    last_day = calendar.monthrange(today.year, today.month)[1]
    create_accounting_period(
        actor=users[UserRole.FINANCE],
        name=f"{today.year:04d}-{today.month:02d}",
        start_date=date(today.year, today.month, 1),
        end_date=date(today.year, today.month, last_day),
    )

    wh = create_warehouse(actor=users[UserRole.WAREHOUSE], code="WH-S2", name="Step2 Timber Yard")
    oak = create_product(
        actor=users[UserRole.WAREHOUSE],
        sku="SHARED-OAK-S2",
        name="SHARED White Oak Plank",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("24.5000"),
        reorder_level=Decimal("100.0000"),
    )
    chair = create_product(
        actor=users[UserRole.WAREHOUSE],
        sku="SHARED-CHAIR-S2",
        name="SHARED Oak Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("65.0000"),
        unit_price=Decimal("199.95"),
        reorder_level=Decimal("2.0000"),
    )
    record_stock_receipt(
        actor=users[UserRole.WAREHOUSE], product=oak, warehouse=wh, quantity=Decimal("40.0000")
    )
    record_stock_receipt(
        actor=users[UserRole.WAREHOUSE], product=chair, warehouse=wh, quantity=Decimal("20.0000")
    )

    supplier = create_supplier(
        actor=users[UserRole.PROCUREMENT], code="SUP-S2", name="SHARED Timber Supply"
    )
    customer = create_customer(
        actor=users[UserRole.SALES], code="CUST-S2", name="SHARED Nordic Buyers"
    )

    _, so_own_payload, _ = create_sales_order(
        actor=users[UserRole.SALES],
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "2.0000"}],
        idempotency_key="s2-so-own",
    )
    so_own = SalesOrder.objects.get(id=so_own_payload["id"])
    dispatch_sales_order(actor=users[UserRole.WAREHOUSE], order=so_own)
    _, inv_payload, _ = create_invoice_from_sales_order(
        actor=users[UserRole.FINANCE],
        sales_order_id=so_own.id,
        idempotency_key="s2-inv-own",
    )

    _, so_peer_payload, _ = create_sales_order(
        actor=peer_sales,
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "1.0000"}],
        idempotency_key="s2-so-peer",
    )
    so_peer = SalesOrder.objects.get(id=so_peer_payload["id"])

    req = create_purchase_requisition(
        actor=users[UserRole.PROCUREMENT],
        warehouse_id=wh.id,
        reason="SHARED Oak replenishment",
        lines=[{"product_id": oak.id, "quantity": Decimal("10.0000")}],
        source_reference_type="sales.SalesOrder",
        source_reference_id=str(so_own.id),
    )
    submit_requisition(actor=users[UserRole.PROCUREMENT], requisition=req)

    po = create_purchase_order(
        actor=users[UserRole.PROCUREMENT],
        supplier_id=supplier.id,
        warehouse_id=wh.id,
        lines=[
            {
                "product_id": oak.id,
                "quantity_ordered": Decimal("10.0000"),
                "unit_cost": "24.5000",
            }
        ],
    )

    create_bom(
        actor=users[UserRole.PRODUCTION],
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("2.0000")}],
    )
    wo = create_work_order(
        actor=users[UserRole.PRODUCTION],
        product_id=chair.id,
        warehouse_id=wh.id,
        quantity_planned=Decimal("3.0000"),
        sales_order_id=so_own.id,
    )

    # Extra audit entry containing sensitive cost, price, supplier_code, and customer_code keys.
    record_audit_event(
        action="sales.order_cost_snapshot_test",
        target_type="sales.SalesOrder",
        target_id=str(so_own.id),
        actor=users[UserRole.SALES],
        before_values={"unit_price": "199.95", "unit_cost": "65.0000", "customer_code": "CUST-S2"},
        after_values={
            "total_amount": "399.90",
            "estimated_unit_cost": "65.0000",
            "supplier_code": "SUP-S2",
            "status": "dispatched",
        },
        company_code="DEFAULT",
    )

    # Cross-company data using the SAME "SHARED" search token!
    other_wh_user = User.objects.create_user(
        username="other_s2_wh",
        email="other_s2_wh@other-co.test",
        full_name="Other WH",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
        company_code="OTHER_CO",
    )
    other_sales = User.objects.create_user(
        username="other_s2_sales",
        email="other_s2_sales@other-co.test",
        full_name="Other Sales",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
        company_code="OTHER_CO",
    )
    other_wh = create_warehouse(actor=other_wh_user, code="WH-EXT2", name="External Yard")
    other_chair = create_product(
        actor=other_wh_user,
        sku="SHARED-EXT-CHAIR",
        name="SHARED External Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("50.0000"),
        unit_price=Decimal("150.00"),
    )
    record_stock_receipt(
        actor=other_wh_user, product=other_chair, warehouse=other_wh, quantity=Decimal("10.0000")
    )
    other_cust = create_customer(
        actor=other_sales, code="CUST-EXT2", name="SHARED External Customer"
    )
    _, other_so_payload, _ = create_sales_order(
        actor=other_sales,
        customer_id=other_cust.id,
        warehouse_id=other_wh.id,
        lines=[{"product_id": other_chair.id, "quantity": "1.0000"}],
        idempotency_key="other-co-so-1",
    )
    other_so = SalesOrder.objects.get(id=other_so_payload["id"])

    return {
        "users": users,
        "wh": wh,
        "oak": oak,
        "chair": chair,
        "so_own": so_own,
        "so_peer": so_peer,
        "req": req,
        "po": po,
        "wo": wo,
        "invoice_id": inv_payload["id"],
        "other_so": other_so,
        "other_chair": other_chair,
    }


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_7_roles_x_endpoints_x_same_and_cross_company_matrix(step2_matrix_data, role):
    """Exhaustive 7-role RBAC, object-permission, redaction, and cross-company isolation matrix."""
    user = step2_matrix_data["users"][role]
    so_own = step2_matrix_data["so_own"]
    so_peer = step2_matrix_data["so_peer"]
    req = step2_matrix_data["req"]
    po = step2_matrix_data["po"]
    wo = step2_matrix_data["wo"]
    invoice_id = step2_matrix_data["invoice_id"]
    other_so = step2_matrix_data["other_so"]
    other_chair = step2_matrix_data["other_chair"]

    client = APIClient()
    client.force_authenticate(user=user)

    # 1. Dashboard endpoint: authorized KPIs populated, unauthorized KPIs are None.
    dash_resp = client.get("/api/v1/reporting/dashboard/")
    assert dash_resp.status_code == 200
    dash = dash_resp.json()
    assert dash["kpis"]["below_reorder_count"] >= 1
    assert (dash["kpis"]["open_orders_count"] is not None) == (role in SALES_ORDER_READ_ROLES)
    assert (dash["kpis"]["in_production_count"] is not None) == (
        role in MANUFACTURING_READ_ROLES
    )
    assert (dash["kpis"]["receivables_total"] is not None) == (role in FINANCE_READ_ROLES)
    assert (dash["kpis"]["pending_approvals_count"] is not None) == (
        role in REQUISITION_READ_ROLES or role in FINANCE_READ_ROLES
    )
    # Cross-company WH-EXT2 / SHARED-EXT-CHAIR must never appear in needs_attention.
    assert all(
        item["document_number"] != other_chair.sku for item in dash["needs_attention"]
    )

    # 2. Search endpoint: applies object permissions per result type, zero cross-company leaks.
    search_resp = client.get("/api/v1/reporting/search/?q=SHARED")
    assert search_resp.status_code == 200
    sdata = search_resp.json()
    product_codes = {item["code"] for item in sdata["products"]}
    assert "SHARED-CHAIR-S2" in product_codes
    assert other_chair.sku not in product_codes

    so_ids = {item["id"] for item in sdata["sales_orders"]}
    if role == UserRole.SALES:
        assert so_ids == {str(so_own.id)}
        assert str(so_peer.id) not in so_ids
    elif role in SALES_ORDER_READ_ROLES:
        assert {str(so_own.id), str(so_peer.id)}.issubset(so_ids)
    else:
        assert so_ids == set()
    assert str(other_so.id) not in so_ids

    assert (len(sdata["requisitions"]) > 0) == (role in REQUISITION_READ_ROLES)
    assert (len(sdata["purchase_orders"]) > 0) == (role in PO_READ_ROLES)
    assert (len(sdata["work_orders"]) > 0) == (role in MANUFACTURING_READ_ROLES)
    assert (len(sdata["invoices"]) > 0) == (role in FINANCE_READ_ROLES)

    # 3. Sales order lifecycle endpoint: RBAC, peer IDOR, cross-company 404, field scoping.
    lc_resp = client.get(f"/api/v1/sales/orders/{so_own.id}/lifecycle/")
    assert lc_resp.status_code == (200 if role in SALES_ORDER_READ_ROLES else 403)
    if lc_resp.status_code == 200:
        stages = {st["key"]: st for st in lc_resp.json()["stages"]}
        assert (stages["invoiced"]["reference"] is not None) == (role in FINANCE_READ_ROLES)
        assert (stages["procurement"]["reference"] is not None) == (role in REQUISITION_READ_ROLES)

    peer_lc = client.get(f"/api/v1/sales/orders/{so_peer.id}/lifecycle/")
    if role == UserRole.SALES:
        assert peer_lc.status_code == 403
    else:
        assert peer_lc.status_code == (200 if role in SALES_ORDER_READ_ROLES else 403)

    other_lc = client.get(f"/api/v1/sales/orders/{other_so.id}/lifecycle/")
    assert other_lc.status_code == (404 if role in SALES_ORDER_READ_ROLES else 403)

    # 4. Entity timeline: returns 200 [] (no 403/404 hints!) on unauthorized or cross-company,
    # and always redacts cost, price, and disallowed fields on permitted timelines.
    checks = [
        ("sales.SalesOrder", str(so_own.id), role in SALES_ORDER_READ_ROLES),
        (
            "sales.SalesOrder",
            str(so_peer.id),
            role in SALES_ORDER_READ_ROLES and role != UserRole.SALES,
        ),
        ("sales.SalesOrder", str(other_so.id), False),
        ("procurement.PurchaseRequisition", str(req.id), role in REQUISITION_READ_ROLES),
        ("procurement.PurchaseOrder", str(po.id), role in PO_READ_ROLES),
        ("manufacturing.WorkOrder", str(wo.id), role in MANUFACTURING_READ_ROLES),
        ("finance.Invoice", str(invoice_id), role in FINANCE_READ_ROLES),
        ("inventory.Product", str(other_chair.id), False),
    ]
    for target_type, target_id, should_have_results in checks:
        tl = client.get(
            f"/api/v1/audit/entity-timeline/?target_type={target_type}&target_id={target_id}"
        )
        assert tl.status_code == 200
        rows = tl.json()["results"]
        if not should_have_results:
            assert rows == []
        else:
            assert len(rows) >= 1
            for row in rows:
                assert "ip_address" not in row
                for vals in (row["before_values"], row["after_values"]):
                    for k, v in vals.items():
                        if "cost" in k.lower() or "price" in k.lower():
                            assert v == "[REDACTED]"
                        if k == "total_amount" and role not in FINANCE_READ_ROLES:
                            assert v == "[REDACTED]"
                        if k == "supplier_code" and role not in PO_READ_ROLES:
                            assert v == "[REDACTED]"


@pytest.mark.django_db
def test_dashboard_fixed_query_count_bound(step2_matrix_data):
    """Dashboard executes within a small fixed number of SQL queries regardless of row volume."""
    mgr = step2_matrix_data["users"][UserRole.MANAGER]
    client = APIClient()
    client.force_authenticate(user=mgr)

    with CaptureQueriesContext(connection) as ctx:
        resp = client.get("/api/v1/reporting/dashboard/")
    assert resp.status_code == 200
    assert len(ctx) <= 12


@pytest.mark.django_db
def test_search_validation_max_limit_wildcard_escape_list_filters_and_throttle(
    step2_matrix_data,
):
    """Search enforces >=2 chars, max 10 per type, LIKE escaping, list ?search=, and throttle."""
    mgr = step2_matrix_data["users"][UserRole.MANAGER]
    wh_user = step2_matrix_data["users"][UserRole.WAREHOUSE]

    # Create 15 products sharing token "WILDMAP" so cap=10 is exercised cleanly.
    for i in range(15):
        create_product(
            actor=wh_user,
            sku=f"WILDMAP-{i:02d}",
            name=f"Wildmap Oak Item {i:02d}",
            product_type=ProductType.RAW_MATERIAL,
        )

    client = APIClient()
    assert client.get("/api/v1/reporting/dashboard/").status_code == 401
    client.force_authenticate(user=mgr)

    # Min 2 chars validation.
    assert client.get("/api/v1/reporting/search/?q=").status_code == 400
    assert client.get("/api/v1/reporting/search/?q=a").status_code == 400

    # Max 10 per entity type.
    capped = client.get("/api/v1/reporting/search/?q=WILDMAP")
    assert capped.status_code == 200
    assert len(capped.json()["products"]) == 10

    # SQL LIKE wildcard characters must NOT match arbitrary rows.
    pct = client.get("/api/v1/reporting/search/?q=%25%25")
    assert pct.status_code == 200
    assert pct.json()["products"] == []
    assert pct.json()["sales_orders"] == []

    underscore = client.get("/api/v1/reporting/search/?q=__")
    assert underscore.status_code == 200
    assert underscore.json()["products"] == []

    # Verify list ?search= parameters across modules.
    assert len(client.get("/api/v1/inventory/products/?search=SHARED-CHAIR").json()["results"]) == 1
    assert len(client.get("/api/v1/inventory/stock/?search=SHARED-OAK").json()["results"]) == 1
    assert len(client.get("/api/v1/sales/orders/?search=SHARED Nordic").json()["results"]) == 2
    assert len(client.get("/api/v1/procurement/requisitions/?search=Oak").json()["results"]) == 1
    assert (
        len(client.get("/api/v1/procurement/purchase-orders/?search=Timber").json()["results"])
        == 1
    )
    assert (
        len(client.get("/api/v1/manufacturing/work-orders/?search=SHARED-CHAIR").json()["results"])
        == 1
    )
    assert len(client.get("/api/v1/finance/invoices/?search=INV-").json()["results"]) == 1

    # Search throttle (60/minute): burst past limit triggers 429 Too Many Requests.
    cache.clear()
    statuses = [client.get("/api/v1/reporting/search/?q=SHARED").status_code for _ in range(62)]
    assert statuses[:60].count(200) == 60
    assert 429 in statuses[60:]
