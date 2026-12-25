"""Provider-side OpenAPI 3 contract verification tests across all domain modules."""
from copy import deepcopy
from decimal import Decimal
import uuid

from drf_spectacular.generators import SchemaGenerator
import jsonschema
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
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

    # OpenAPI 3.0 nullable: true -> allow JSON null alongside declared type/$ref/allOf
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
    """Every core API endpoint response strictly conforms to its OpenAPI 3.0.3 schema."""
    spec = SchemaGenerator().get_schema(request=None, public=True)
    pw = "Contract!Provider#2026$"

    mgr = User.objects.create_user(
        username="contract_mgr",
        email="contract_mgr@apex-erp.test",
        full_name="Contract Manager",
        password=pw,
        role=UserRole.MANAGER,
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
    record_stock_receipt(actor=mgr, product=plank, warehouse=wh, quantity=Decimal("40.0000"))
    record_stock_receipt(actor=mgr, product=chair, warehouse=wh, quantity=Decimal("20.0000"))
    create_customer(actor=mgr, code="CTR-CUST", name="Contract Customer")
    create_supplier(actor=mgr, code="CTR-SUP", name="Contract Supplier")

    client = APIClient()

    # 1. Public boot endpoints: session check + CSRF + login
    sess_resp = client.get("/api/v1/accounts/auth/session/")
    assert sess_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/auth/session/",
        method="get",
        status_code=200,
        payload=sess_resp.json(),
    )

    csrf_resp = client.get("/api/v1/accounts/auth/csrf/")
    assert csrf_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/auth/csrf/",
        method="get",
        status_code=200,
        payload=csrf_resp.json(),
    )

    login_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "contract_mgr", "password": pw},
        format="json",
    )
    assert login_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/accounts/auth/login/",
        method="post",
        status_code=200,
        payload=login_resp.json(),
    )
    token = login_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    # 2. Collection & detail GET endpoints across all modules
    get_checks = [
        "/api/v1/accounts/me/",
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
        "/api/v1/finance/journal-entries/",
    ]
    for raw_path in get_checks:
        schema_path = raw_path.split("?", 1)[0]
        resp = client.get(raw_path)
        assert resp.status_code == 200, f"GET {raw_path} failed: {resp.status_code}"
        _assert_matches_openapi(
            spec, path=schema_path, method="get", status_code=200, payload=resp.json()
        )

    # 3. Stateful POST contract: SalesOrder (including additive priority) + BOM + Lifecycle
    cust_id = client.get("/api/v1/sales/customers/").json()["results"][0]["id"]
    so_resp = client.post(
        "/api/v1/sales/orders/",
        {
            "customer_id": cust_id,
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
    lc_resp = client.get(f"/api/v1/sales/orders/{so_id}/lifecycle/")
    assert lc_resp.status_code == 200
    _assert_matches_openapi(
        spec,
        path="/api/v1/sales/orders/{id}/lifecycle/",
        method="get",
        status_code=200,
        payload=lc_resp.json(),
    )

    bom_resp = client.post(
        "/api/v1/manufacturing/boms/",
        {
            "product_id": str(chair.id),
            "activate": True,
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
