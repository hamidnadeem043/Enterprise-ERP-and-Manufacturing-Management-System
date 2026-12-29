"""Provider-side OpenAPI 3 contract verification tests across all React client endpoints."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
import uuid

from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
import jsonschema
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.finance.services import (
    create_accounting_period,
    ensure_default_chart_of_accounts,
)
from apps.inventory.models import ProductType
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.procurement.services import create_supplier
from apps.sales.services import create_customer


def _openapi_to_jsonschema(node, root_components: dict):
    """Convert OpenAPI 3.0 schema fragment into Draft-7/2020-12 JSON Schema with $defs."""
    if isinstance(node, list):
        return [_openapi_to_jsonschema(item, root_components) for item in node]
    if not isinstance(node, dict):
        return node

    converted = {}
    for k, v in node.items():
        if k == "$ref" and isinstance(v, str) and v.startswith("#/components/schemas/"):
            converted[k] = "#/$defs/" + v[len("#/components/schemas/"):]
        elif k in ("nullable", "readOnly", "writeOnly", "discriminator"):
            continue
        elif k == "allOf":
            converted["allOf"] = [_openapi_to_jsonschema(sub, root_components) for sub in v]
        else:
            converted[k] = _openapi_to_jsonschema(v, root_components)

    if node.get("nullable"):
        if "type" in converted:
            t = converted["type"]
            converted["type"] = (
                [t, "null"] if isinstance(t, str) else list(dict.fromkeys([*t, "null"]))
            )
        elif "$ref" in converted or "allOf" in converted:
            base = deepcopy(converted)
            converted = {"anyOf": [base, {"type": "null"}]}
    return converted


def _assert_matches_openapi(
    spec: dict,
    *,
    path: str,
    method: str,
    status_code: int,
    payload: dict | list,
) -> None:
    path_item = spec["paths"][path]
    op = path_item[method.lower()]
    resp_spec = op["responses"][str(status_code)]
    schema_ref = resp_spec["content"]["application/json"]["schema"]
    defs = {
        name: _openapi_to_jsonschema(comp, spec["components"]["schemas"])
        for name, comp in spec["components"]["schemas"].items()
    }
    json_schema = _openapi_to_jsonschema(schema_ref, spec["components"]["schemas"])
    json_schema["$defs"] = defs
    jsonschema.validate(instance=payload, schema=json_schema)


@pytest.mark.django_db
def test_provider_responses_conform_to_openapi_schema():
    """Verify every endpoint consumed by React validates against OpenAPI 3.0.3."""
    spec = SchemaGenerator().get_schema(request=None, public=True)
    pw = "Contract!Provider#2026$"

    mgr = User.objects.create_user(
        username="contract_mgr",
        email="contract_mgr@apex-erp.test",
        full_name="Contract Manager",
        password=pw,
        role=UserRole.MANAGER,
    )
    User.objects.create_user(
        username="contract_peer",
        email="contract_peer@apex-erp.test",
        full_name="Contract Peer",
        password=pw,
        role=UserRole.ADMIN,
    )
    User.objects.create_user(
        username="contract_fin",
        email="contract_fin@apex-erp.test",
        full_name="Contract Finance",
        password=pw,
        role=UserRole.FINANCE,
    )
    ensure_default_chart_of_accounts(company_code="DEFAULT")
    period_start = timezone.localdate().replace(day=1)
    create_accounting_period(
        actor=mgr,
        name="CTR-OPEN",
        start_date=period_start,
        end_date=period_start + timedelta(days=30),
    )

    wh = create_warehouse(actor=mgr, code="WH-CTR", name="Contract Yard")
    plank = create_product(
        actor=mgr,
        sku="CTR-PLANK",
        name="Contract Plank",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("20.0000"),
    )
    chair = create_product(
        actor=mgr,
        sku="CTR-CHAIR",
        name="Contract Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("60.0000"),
        unit_price=Decimal("150.00"),
    )
    record_stock_receipt(actor=mgr, product=plank, warehouse=wh, quantity=Decimal("60.0000"))
    record_stock_receipt(actor=mgr, product=chair, warehouse=wh, quantity=Decimal("30.0000"))
    create_customer(actor=mgr, code="CTR-CUST", name="Contract Customer")
    supplier = create_supplier(actor=mgr, code="CTR-SUP", name="Contract Supplier")

    def make_client(username: str) -> tuple[APIClient, dict]:
        c = APIClient()
        login_r = c.post(
            "/api/v1/accounts/auth/login/",
            {"username": username, "password": pw},
            format="json",
        )
        assert login_r.status_code == 200
        _assert_matches_openapi(
            spec,
            path="/api/v1/accounts/auth/login/",
            method="post",
            status_code=200,
            payload=login_r.json(),
        )
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {login_r.json()['access']}")
        return c, login_r.json()

    anon = APIClient()
    sess_resp = anon.get("/api/v1/accounts/auth/session/")
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/auth/session/",
        method="get",
        status_code=200,
        payload=sess_resp.json(),
    )
    csrf_resp = anon.get("/api/v1/accounts/auth/csrf/")
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/auth/csrf/",
        method="get",
        status_code=200,
        payload=csrf_resp.json(),
    )

    client, _ = make_client("contract_mgr")
    peer_client, _ = make_client("contract_peer")
    fin_client, _ = make_client("contract_fin")

    # Cookie-based CSRF refresh & logout contract check
    peer_csrf = peer_client.cookies["csrftoken"].value
    ref_resp = peer_client.post(
        "/api/v1/accounts/auth/refresh/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=peer_csrf,
    )
    assert ref_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/auth/refresh/",
        method="post",
        status_code=200,
        payload=ref_resp.json(),
    )
    peer_client.credentials(HTTP_AUTHORIZATION=f"Bearer {ref_resp.json()['access']}")

    # Account endpoints
    me_resp = client.get("/api/v1/accounts/me/")
    _assert_matches_openapi(
        spec, path="/api/v1/accounts/me/", method="get", status_code=200, payload=me_resp.json()
    )
    patch_user_resp = peer_client.patch(
        f"/api/v1/accounts/users/{mgr.id}/",
        {"full_name": "Contract Manager Updated"},
        format="json",
    )
    assert patch_user_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/users/{id}/",
        method="patch",
        status_code=200,
        payload=patch_user_resp.json(),
    )
    unlock_resp = peer_client.post(f"/api/v1/accounts/users/{mgr.id}/unlock/", {}, format="json")
    assert unlock_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/users/{id}/unlock/",
        method="post",
        status_code=200,
        payload=unlock_resp.json(),
    )

    # Inventory POST endpoints
    rcpt_resp = client.post(
        "/api/v1/inventory/receipts/",
        {"product_id": str(plank.id), "warehouse_id": str(wh.id), "quantity": "5.0000"},
        format="json",
    )
    assert rcpt_resp.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/inventory/receipts/",
        method="post",
        status_code=201,
        payload=rcpt_resp.json(),
    )
    adj_resp = client.post(
        "/api/v1/inventory/adjustments/",
        {
            "product_id": str(plank.id),
            "warehouse_id": str(wh.id),
            "quantity_delta": "1.0000",
            "notes": "Cycle count gain",
        },
        format="json",
    )
    assert adj_resp.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/inventory/adjustments/",
        method="post",
        status_code=201,
        payload=adj_resp.json(),
    )

    # Sales customer + draft order -> reserve -> dispatch -> cancel flow
    cust_post = client.post(
        "/api/v1/sales/customers/",
        {"code": "CTR-CUST-2", "name": "Second Contract Customer"},
        format="json",
    )
    assert cust_post.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/customers/",
        method="post",
        status_code=201,
        payload=cust_post.json(),
    )

    draft_so = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": cust_post.json()["id"],
            "warehouse_id": str(wh.id),
            "auto_reserve": False,
            "lines": [{"product_id": str(chair.id), "quantity": "1.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )
    assert draft_so.status_code == 201
    draft_so_id = draft_so.json()["id"]
    res_so = client.post(f"/api/v1/sales/orders/{draft_so_id}/reserve/", {}, format="json")
    assert res_so.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/orders/{id}/reserve/",
        method="post",
        status_code=200,
        payload=res_so.json(),
    )
    cancel_so = client.post(
        f"/api/v1/sales/orders/{draft_so_id}/cancel/",
        {"reason": "Contract test cancel"},
        format="json",
    )
    assert cancel_so.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/orders/{id}/cancel/",
        method="post",
        status_code=200,
        payload=cancel_so.json(),
    )

    so_resp = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": cust_post.json()["id"],
            "warehouse_id": str(wh.id),
            "priority": "expedited",
            "lines": [{"product_id": str(chair.id), "quantity": "2.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )
    assert so_resp.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/orders/",
        method="post",
        status_code=201,
        payload=so_resp.json(),
    )
    so_id = so_resp.json()["id"]

    so_det = client.get(f"/api/v1/sales/orders/{so_id}/")
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/orders/{id}/",
        method="get",
        status_code=200,
        payload=so_det.json(),
    )
    lc_resp = client.get(f"/api/v1/sales/orders/{so_id}/lifecycle/")
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/orders/{id}/lifecycle/",
        method="get",
        status_code=200,
        payload=lc_resp.json(),
    )
    disp_so = client.post(f"/api/v1/sales/orders/{so_id}/dispatch/", {}, format="json")
    assert disp_so.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/orders/{id}/dispatch/",
        method="post",
        status_code=200,
        payload=disp_so.json(),
    )

    # Audit entity timeline check on the sales order
    tl_resp = client.get(
        f"/api/v1/audit/entity-timeline/?target_type=sales.SalesOrder&target_id={so_id}"
    )
    assert tl_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/audit/entity-timeline/",
        method="get",
        status_code=200,
        payload=tl_resp.json(),
    )

    # Procurement flow (with SoD across mgr and peer_client)
    pr_post = client.post(
        "/api/v1/procurement/requisitions/",
        {
            "warehouse_id": str(wh.id),
            "reason": "Contract replenishment",
            "lines": [{"product_id": str(plank.id), "quantity": "6.0000"}],
        },
        format="json",
    )
    assert pr_post.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/requisitions/",
        method="post",
        status_code=201,
        payload=pr_post.json(),
    )
    pr_id = pr_post.json()["id"]

    pr_sub = client.post(f"/api/v1/procurement/requisitions/{pr_id}/submit/", {}, format="json")
    assert pr_sub.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/requisitions/{id}/submit/",
        method="post",
        status_code=200,
        payload=pr_sub.json(),
    )

    pr_rej = client.post(
        "/api/v1/procurement/requisitions/",
        {
            "warehouse_id": str(wh.id),
            "reason": "Contract reject test",
            "lines": [{"product_id": str(plank.id), "quantity": "1.0000"}],
        },
        format="json",
    )
    pr_rej_id = pr_rej.json()["id"]
    client.post(f"/api/v1/procurement/requisitions/{pr_rej_id}/submit/", {}, format="json")
    rej_resp = peer_client.post(
        f"/api/v1/procurement/requisitions/{pr_rej_id}/reject/",
        {"reason": "No longer needed"},
        format="json",
    )
    assert rej_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/requisitions/{id}/reject/",
        method="post",
        status_code=200,
        payload=rej_resp.json(),
    )

    pr_app = peer_client.post(
        f"/api/v1/procurement/requisitions/{pr_id}/approve/", {}, format="json"
    )
    assert pr_app.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/requisitions/{id}/approve/",
        method="post",
        status_code=200,
        payload=pr_app.json(),
    )

    po_conv = peer_client.post(
        f"/api/v1/procurement/requisitions/{pr_id}/convert/",
        {"supplier_id": str(supplier.id)},
        format="json",
    )
    assert po_conv.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/requisitions/{id}/convert/",
        method="post",
        status_code=201,
        payload=po_conv.json(),
    )
    po_id = po_conv.json()["id"]
    po_line_id = po_conv.json()["lines"][0]["id"]

    # Peer created the PO on convert, so mgr issues it (SoD)
    po_issue = client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/issue/", {}, format="json"
    )
    assert po_issue.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/purchase-orders/{id}/issue/",
        method="post",
        status_code=200,
        payload=po_issue.json(),
    )
    po_rcpt = client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
        {"lines": [{"po_line_id": po_line_id, "quantity_received": "6.0000"}]},
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )
    assert po_rcpt.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/purchase-orders/{id}/receive/",
        method="post",
        status_code=201,
        payload=po_rcpt.json(),
    )

    # Draft PO cancel check
    pr_c = client.post(
        "/api/v1/procurement/requisitions/",
        {
            "warehouse_id": str(wh.id),
            "reason": "PO cancel contract check",
            "lines": [{"product_id": str(plank.id), "quantity": "2.0000"}],
        },
        format="json",
    ).json()["id"]
    client.post(f"/api/v1/procurement/requisitions/{pr_c}/submit/", {}, format="json")
    peer_client.post(f"/api/v1/procurement/requisitions/{pr_c}/approve/", {}, format="json")
    po_c_id = peer_client.post(
        f"/api/v1/procurement/requisitions/{pr_c}/convert/",
        {"supplier_id": str(supplier.id)},
        format="json",
    ).json()["id"]
    po_cancel = client.post(
        f"/api/v1/procurement/purchase-orders/{po_c_id}/cancel/", {}, format="json"
    )
    assert po_cancel.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/procurement/purchase-orders/{id}/cancel/",
        method="post",
        status_code=200,
        payload=po_cancel.json(),
    )

    # Manufacturing BOMs & Work Orders
    bom_resp = client.post(
        "/api/v1/manufacturing/boms/",
        {
            "product_id": str(chair.id),
            "activate": False,
            "lines": [{"component_id": str(plank.id), "quantity_per_unit": "2.0000"}],
        },
        format="json",
    )
    assert bom_resp.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/manufacturing/boms/",
        method="post",
        status_code=201,
        payload=bom_resp.json(),
    )
    bom_act = client.post(
        f"/api/v1/manufacturing/boms/{bom_resp.json()['id']}/activate/", {}, format="json"
    )
    assert bom_act.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/manufacturing/boms/{id}/activate/",
        method="post",
        status_code=200,
        payload=bom_act.json(),
    )

    wo_post = client.post(
        "/api/v1/manufacturing/work-orders/",
        {
            "product_id": str(chair.id),
            "warehouse_id": str(wh.id),
            "quantity_planned": "2.0000",
        },
        format="json",
    )
    assert wo_post.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/manufacturing/work-orders/",
        method="post",
        status_code=201,
        payload=wo_post.json(),
    )
    wo_id = wo_post.json()["id"]
    wo_rel = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/release/",
        {"create_shortage_requisition": False},
        format="json",
    )
    assert wo_rel.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/manufacturing/work-orders/{id}/release/",
        method="post",
        status_code=200,
        payload=wo_rel.json(),
    )
    wo_prod = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
        {"quantity_produced": "1.0000"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )
    assert wo_prod.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/manufacturing/work-orders/{id}/produce/",
        method="post",
        status_code=201,
        payload=wo_prod.json(),
    )
    wo_comp = client.post(f"/api/v1/manufacturing/work-orders/{wo_id}/complete/", {}, format="json")
    assert wo_comp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/manufacturing/work-orders/{id}/complete/",
        method="post",
        status_code=200,
        payload=wo_comp.json(),
    )

    wo_c_id = client.post(
        "/api/v1/manufacturing/work-orders/",
        {"product_id": str(chair.id), "warehouse_id": str(wh.id), "quantity_planned": "1.0000"},
        format="json",
    ).json()["id"]
    wo_cancel = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_c_id}/cancel/", {}, format="json"
    )
    assert wo_cancel.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/manufacturing/work-orders/{id}/cancel/",
        method="post",
        status_code=200,
        payload=wo_cancel.json(),
    )

    # Finance: Invoice, Payment, Void (on second order), Manual Journal (SoD), Periods, Reports
    inv_post = client.post(
        "/api/v1/finance/invoices/",
        {"sales_order_id": so_id},
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )
    assert inv_post.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/invoices/",
        method="post",
        status_code=201,
        payload=inv_post.json(),
    )
    inv_id = inv_post.json()["id"]

    pmt_post = client.post(
        "/api/v1/finance/payments/",
        {"invoice_id": inv_id, "amount": "50.00"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )
    assert pmt_post.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/payments/",
        method="post",
        status_code=201,
        payload=pmt_post.json(),
    )

    # Void contract check on a separate dispatched order invoice
    so_void = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": cust_post.json()["id"],
            "warehouse_id": str(wh.id),
            "lines": [{"product_id": str(chair.id), "quantity": "1.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    ).json()["id"]
    client.post(f"/api/v1/sales/orders/{so_void}/dispatch/", {}, format="json")
    inv_void_id = client.post(
        "/api/v1/finance/invoices/",
        {"sales_order_id": so_void},
        format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    ).json()["id"]
    inv_void_resp = client.post(
        f"/api/v1/finance/invoices/{inv_void_id}/void/",
        {"reason": "Contract void test"},
        format="json",
    )
    assert inv_void_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/invoices/{id}/void/",
        method="post",
        status_code=200,
        payload=inv_void_resp.json(),
    )

    accounts = client.get("/api/v1/finance/accounts/").json()["results"]
    cash_id = next(a["id"] for a in accounts if a["code"] == "1000")
    rev_id = next(a["id"] for a in accounts if a["code"] == "4000")
    je_post = client.post(
        "/api/v1/finance/journal-entries/",
        {
            "description": "Contract manual journal",
            "lines": [
                {"account_id": cash_id, "debit": "25.00", "credit": "0.00"},
                {"account_id": rev_id, "debit": "0.00", "credit": "25.00"},
            ],
        },
        format="json",
    )
    assert je_post.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/journal-entries/",
        method="post",
        status_code=201,
        payload=je_post.json(),
    )
    je_id = je_post.json()["id"]
    je_sub = client.post(f"/api/v1/finance/journal-entries/{je_id}/submit/", {}, format="json")
    assert je_sub.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/journal-entries/{id}/submit/",
        method="post",
        status_code=200,
        payload=je_sub.json(),
    )
    # Finance peer posts (SoD), then mgr reverses
    je_posted = fin_client.post(
        f"/api/v1/finance/journal-entries/{je_id}/post/", {}, format="json"
    )
    assert je_posted.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/journal-entries/{id}/post/",
        method="post",
        status_code=200,
        payload=je_posted.json(),
    )
    je_rev = client.post(
        f"/api/v1/finance/journal-entries/{je_id}/reverse/",
        {"reason": "Contract reversal test"},
        format="json",
    )
    assert je_rev.status_code == 201
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/journal-entries/{id}/reverse/",
        method="post",
        status_code=201,
        payload=je_rev.json(),
    )

    period_id = client.get("/api/v1/finance/periods/").json()["results"][0]["id"]
    p_close = client.post(f"/api/v1/finance/periods/{period_id}/close/", {}, format="json")
    assert p_close.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/periods/{id}/close/",
        method="post",
        status_code=200,
        payload=p_close.json(),
    )
    p_reopen = client.post(f"/api/v1/finance/periods/{period_id}/reopen/", {}, format="json")
    assert p_reopen.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/finance/periods/{id}/reopen/",
        method="post",
        status_code=200,
        payload=p_reopen.json(),
    )

    # All GET collection & report endpoints consumed by React
    get_checks = [
        "/api/v1/accounts/users/",
        "/api/v1/audit/logs/",
        "/api/v1/reporting/dashboard/",
        "/api/v1/reporting/search/?q=CTR",
        "/api/v1/inventory/warehouses/",
        "/api/v1/inventory/products/",
        "/api/v1/inventory/stock/",
        "/api/v1/inventory/transactions/",
        "/api/v1/sales/customers/",
        "/api/v1/sales/orders/",
        "/api/v1/procurement/suppliers/",
        "/api/v1/procurement/requisitions/",
        "/api/v1/procurement/purchase-orders/",
        "/api/v1/manufacturing/boms/",
        "/api/v1/manufacturing/work-orders/",
        "/api/v1/finance/accounts/",
        "/api/v1/finance/periods/",
        "/api/v1/finance/invoices/",
        "/api/v1/finance/payments/",
        "/api/v1/finance/journal-entries/",
        "/api/v1/finance/reports/trial-balance/",
        "/api/v1/finance/reports/account-ledger/?account_code=1000",
        "/api/v1/finance/reports/ar-aging/",
        "/api/v1/finance/reports/inventory-valuation/",
    ]
    for raw_path in get_checks:
        schema_path = raw_path.split("?", 1)[0]
        resp = client.get(raw_path)
        assert resp.status_code == 200, f"GET {raw_path} failed: {resp.status_code}"
        _assert_matches_openapi(
            spec, path=schema_path, method="get", status_code=200, payload=resp.json()
        )

    # Logout last
    out_resp = peer_client.post(
        "/api/v1/accounts/auth/logout/", {}, format="json", HTTP_X_CSRFTOKEN=peer_csrf
    )
    assert out_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/auth/logout/",
        method="post",
        status_code=200,
        payload=out_resp.json(),
    )
