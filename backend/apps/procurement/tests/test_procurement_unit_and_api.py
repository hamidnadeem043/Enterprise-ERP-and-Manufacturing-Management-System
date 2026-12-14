"""Unit, separation-of-duties, partial-receipt, shortage, RBAC, and IDOR tests for procurement."""
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog
from apps.inventory.models import ProductType, StockBalance
from apps.inventory.selectors import derive_stock_from_ledger
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.procurement.models import (
    GoodsReceipt,
    PurchaseOrder,
    PurchaseOrderStatus,
    PurchaseRequisition,
    PurchaseRequisitionStatus,
    Supplier,
)
from apps.procurement.services import (
    InvalidProcurementTransitionError,
    SeparationOfDutiesError,
    approve_requisition,
    cancel_purchase_order,
    create_supplier,
    issue_purchase_order,
    reject_requisition,
)

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture
def proc_setup(db):
    users = {
        role: User.objects.create_user(
            username=f"proc_{role}",
            email=f"proc_{role}@apex-erp.test",
            full_name=f"Proc {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
        for role in UserRole.values
    }
    wh_user = users[UserRole.WAREHOUSE]
    proc_user = users[UserRole.PROCUREMENT]

    wh = create_warehouse(actor=wh_user, code="WH-PROC", name="Timber Receiving Yard")
    oak = create_product(
        actor=wh_user,
        sku="OAK-PLANK-8FT",
        name="White Oak Plank 8ft",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("24.5000"),
        unit_price=Decimal("0.00"),
    )
    screws = create_product(
        actor=wh_user,
        sku="BRASS-SCREWS",
        name="Brass Screws Box",
        product_type=ProductType.COMPONENT,
        unit_cost=Decimal("8.2500"),
        unit_price=Decimal("0.00"),
    )
    record_stock_receipt(actor=wh_user, product=oak, warehouse=wh, quantity=Decimal("4.0000"))

    supplier = create_supplier(
        actor=proc_user,
        code="SUP-HARDWOOD",
        name="Northern Hardwoods Co.",
        email="orders@northernhardwoods.test",
    )
    return {
        "users": users,
        "warehouse": wh,
        "oak": oak,
        "screws": screws,
        "supplier": supplier,
    }


@pytest.mark.django_db
def test_requisition_to_po_to_partial_and_full_receipt_with_sod_and_audit(proc_setup):
    proc_user = proc_setup["users"][UserRole.PROCUREMENT]
    manager = proc_setup["users"][UserRole.MANAGER]
    wh_user = proc_setup["users"][UserRole.WAREHOUSE]
    wh = proc_setup["warehouse"]
    oak = proc_setup["oak"]
    screws = proc_setup["screws"]
    supplier = proc_setup["supplier"]

    proc_client = APIClient()
    proc_client.force_authenticate(user=proc_user)

    # 1. Shortage proposal: need 14 oak (4 available -> shortage 10), need 5 screws (0 avail -> 5).
    shortage_resp = proc_client.post(
        "/api/v1/procurement/requisitions/propose-shortage/",
        {
            "warehouse_id": str(wh.id),
            "reason": "Replenish materials for Chair Batch #101",
            "auto_create_draft": True,
            "requirements": [
                {"product_id": str(oak.id), "needed_quantity": "14.0000"},
                {"product_id": str(screws.id), "needed_quantity": "5.0000"},
            ],
        },
        format="json",
    )
    assert shortage_resp.status_code == 200
    body = shortage_resp.json()
    assert len(body["shortages"]) == 2
    req_id = body["requisition"]["id"]
    assert body["requisition"]["status"] == PurchaseRequisitionStatus.DRAFT

    # Verify calculated shortage quantities (14-4=10, 5-0=5).
    req_lines = {ln["product_sku"]: ln["quantity"] for ln in body["requisition"]["lines"]}
    assert req_lines["OAK-PLANK-8FT"] == "10.0000"
    assert req_lines["BRASS-SCREWS"] == "5.0000"

    # 2. Submit requisition.
    submit_resp = proc_client.post(f"/api/v1/procurement/requisitions/{req_id}/submit/")
    assert submit_resp.status_code == 200
    assert submit_resp.json()["status"] == PurchaseRequisitionStatus.SUBMITTED
    assert AuditLog.objects.filter(
        action="procurement.requisition_submitted", target_id=req_id
    ).exists()

    # 3. Separation of duties: requester CANNOT approve or reject their own requisition (403).
    self_approve = proc_client.post(f"/api/v1/procurement/requisitions/{req_id}/approve/")
    assert self_approve.status_code == 403
    assert self_approve.json()["error"]["code"] == "separation_of_duties_violation"

    req_obj = PurchaseRequisition.objects.get(id=req_id)
    with pytest.raises(SeparationOfDutiesError):
        reject_requisition(actor=proc_user, requisition=req_obj, reason="Self reject")

    # 4. Manager approves requisition.
    mgr_client = APIClient()
    mgr_client.force_authenticate(user=manager)
    approve_resp = mgr_client.post(f"/api/v1/procurement/requisitions/{req_id}/approve/")
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == PurchaseRequisitionStatus.APPROVED
    assert AuditLog.objects.filter(
        action="procurement.requisition_approved", target_id=req_id
    ).exists()

    # 5. Convert approved requisition -> DRAFT PO (snapshots unit cost & currency).
    conv_resp = proc_client.post(
        f"/api/v1/procurement/requisitions/{req_id}/convert/",
        {"supplier_id": str(supplier.id)},
        format="json",
    )
    assert conv_resp.status_code == 201
    po_body = conv_resp.json()
    po_id = po_body["id"]
    assert po_body["status"] == PurchaseOrderStatus.DRAFT
    # 10 * 24.50 = 245.00; 5 * 8.25 = 41.25; total = 286.25
    assert po_body["total_amount"] == "286.25"
    assert po_body["currency"] == "USD"

    # Mutating product cost later does not affect snapshotted PO line cost.
    oak.unit_cost = Decimal("99.0000")
    oak.save(update_fields=["unit_cost"])
    assert (
        proc_client.get(f"/api/v1/procurement/purchase-orders/{po_id}/").json()["total_amount"]
        == "286.25"
    )

    # 6. Separation of duties on PO issuance: creator (proc_user) CANNOT issue own PO.
    self_issue = proc_client.post(f"/api/v1/procurement/purchase-orders/{po_id}/issue/")
    assert self_issue.status_code == 403
    assert self_issue.json()["error"]["code"] == "separation_of_duties_violation"

    issue_resp = mgr_client.post(f"/api/v1/procurement/purchase-orders/{po_id}/issue/")
    assert issue_resp.status_code == 200
    assert issue_resp.json()["status"] == PurchaseOrderStatus.ISSUED
    assert AuditLog.objects.filter(action="procurement.po_issued", target_id=po_id).exists()

    po_lines = {ln["product_sku"]: ln["id"] for ln in issue_resp.json()["lines"]}

    # 7. Goods receipt: procurement role CANNOT record receipts (403); warehouse CAN.
    wh_client = APIClient()
    wh_client.force_authenticate(user=wh_user)

    partial_payload = {
        "receipt_number": "GR-2026-001",
        "notes": "First truckload",
        "lines": [{"po_line_id": po_lines["OAK-PLANK-8FT"], "quantity_received": "6.0000"}],
    }
    assert (
        proc_client.post(
            f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
            partial_payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="gr-key-1",
        ).status_code
        == 403
    )

    gr1 = wh_client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
        partial_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="gr-key-1",
    )
    assert gr1.status_code == 201
    assert (
        PurchaseOrder.objects.get(id=po_id).status == PurchaseOrderStatus.PARTIALLY_RECEIVED
    )
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal(
        "10.0000"
    )

    # Replaying same Idempotency-Key + same payload returns original receipt without double stock.
    gr1_replay = wh_client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
        partial_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="gr-key-1",
    )
    assert gr1_replay.status_code == 201
    assert gr1_replay.json()["id"] == gr1.json()["id"]
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal(
        "10.0000"
    )

    # Same Idempotency-Key with a different payload must return 409 Conflict.
    gr1_conflict = wh_client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
        {
            "receipt_number": "GR-2026-001",
            "notes": "Tampered quantity",
            "lines": [{"po_line_id": po_lines["OAK-PLANK-8FT"], "quantity_received": "2.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="gr-key-1",
    )
    assert gr1_conflict.status_code == 409
    assert gr1_conflict.json()["error"]["code"] == "duplicate_receipt"

    # Duplicate receipt_number with a NEW Idempotency-Key returns 409 Conflict.
    dup_num = wh_client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
        {
            "receipt_number": "GR-2026-001",
            "lines": [{"po_line_id": po_lines["OAK-PLANK-8FT"], "quantity_received": "1.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="gr-key-new",
    )
    assert dup_num.status_code == 409
    assert dup_num.json()["error"]["code"] == "duplicate_receipt"

    # Over-receipt (> remaining 4.0000 oak) returns 409 Conflict and writes nothing.
    over = wh_client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
        {
            "receipt_number": "GR-2026-OVER",
            "lines": [{"po_line_id": po_lines["OAK-PLANK-8FT"], "quantity_received": "5.0000"}],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="gr-key-over",
    )
    assert over.status_code == 409
    assert over.json()["error"]["code"] == "over_receipt_not_allowed"
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal(
        "10.0000"
    )

    # Final receipt completes all remaining quantities -> PO transitions to RECEIVED.
    gr2 = wh_client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/receive/",
        {
            "receipt_number": "GR-2026-002",
            "lines": [
                {"po_line_id": po_lines["OAK-PLANK-8FT"], "quantity_received": "4.0000"},
                {"po_line_id": po_lines["BRASS-SCREWS"], "quantity_received": "5.0000"},
            ],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="gr-key-2",
    )
    assert gr2.status_code == 201
    assert PurchaseOrder.objects.get(id=po_id).status == PurchaseOrderStatus.RECEIVED
    assert GoodsReceipt.objects.count() == 2

    derived_oak = derive_stock_from_ledger(
        company_code="DEFAULT", product_id=oak.id, warehouse_id=wh.id
    )
    assert derived_oak["quantity_on_hand"] == Decimal("14.0000")
    assert AuditLog.objects.filter(action="procurement.goods_received", target_id=po_id).exists()


@pytest.mark.django_db
def test_requisition_reject_and_po_cancel_state_machine_and_audit(proc_setup):
    proc_user = proc_setup["users"][UserRole.PROCUREMENT]
    manager = proc_setup["users"][UserRole.MANAGER]
    wh = proc_setup["warehouse"]
    oak = proc_setup["oak"]
    supplier = proc_setup["supplier"]

    proc_client = APIClient()
    proc_client.force_authenticate(user=proc_user)
    mgr_client = APIClient()
    mgr_client.force_authenticate(user=manager)

    req_resp = proc_client.post(
        "/api/v1/procurement/requisitions/",
        {
            "warehouse_id": str(wh.id),
            "reason": "Urgent restock",
            "lines": [{"product_id": str(oak.id), "quantity": "2.0000"}],
        },
        format="json",
    )
    req_id = req_resp.json()["id"]
    proc_client.post(f"/api/v1/procurement/requisitions/{req_id}/submit/")

    rej_resp = mgr_client.post(
        f"/api/v1/procurement/requisitions/{req_id}/reject/",
        {"reason": "Budget freeze for Q4"},
        format="json",
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == PurchaseRequisitionStatus.REJECTED
    assert AuditLog.objects.filter(
        action="procurement.requisition_rejected", target_id=req_id
    ).exists()

    req_obj = PurchaseRequisition.objects.get(id=req_id)
    with pytest.raises(InvalidProcurementTransitionError):
        approve_requisition(actor=manager, requisition=req_obj)

    po_resp = proc_client.post(
        "/api/v1/procurement/purchase-orders/",
        {
            "supplier_id": str(supplier.id),
            "warehouse_id": str(wh.id),
            "lines": [{"product_id": str(oak.id), "quantity_ordered": "5.0000"}],
        },
        format="json",
    )
    po_id = po_resp.json()["id"]
    cancel_resp = proc_client.post(
        f"/api/v1/procurement/purchase-orders/{po_id}/cancel/",
        {"reason": "Supplier lead time too long"},
        format="json",
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == PurchaseOrderStatus.CANCELLED
    assert AuditLog.objects.filter(action="procurement.po_cancelled", target_id=po_id).exists()

    po_obj = PurchaseOrder.objects.get(id=po_id)
    with pytest.raises(InvalidProcurementTransitionError):
        issue_purchase_order(actor=manager, purchase_order=po_obj)
    with pytest.raises(InvalidProcurementTransitionError):
        cancel_purchase_order(actor=proc_user, purchase_order=po_obj)


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_procurement_role_matrix_and_company_idor(proc_setup, role):
    supplier = proc_setup["supplier"]
    wh = proc_setup["warehouse"]
    oak = proc_setup["oak"]

    client = APIClient()
    assert client.get("/api/v1/procurement/suppliers/").status_code == 401

    client.force_authenticate(user=proc_setup["users"][role])

    can_write_proc = role in (UserRole.PROCUREMENT, UserRole.MANAGER, UserRole.ADMIN)
    can_read_sup_po = role in (
        UserRole.PROCUREMENT,
        UserRole.WAREHOUSE,
        UserRole.FINANCE,
        UserRole.MANAGER,
        UserRole.ADMIN,
    )
    can_read_req = can_read_sup_po or role == UserRole.PRODUCTION

    assert client.get("/api/v1/procurement/suppliers/").status_code == (
        200 if can_read_sup_po else 403
    )
    assert client.get("/api/v1/procurement/purchase-orders/").status_code == (
        200 if can_read_sup_po else 403
    )
    assert client.get("/api/v1/procurement/receipts/").status_code == (
        200 if can_read_sup_po else 403
    )
    assert client.get("/api/v1/procurement/requisitions/").status_code == (
        200 if can_read_req else 403
    )

    sup_post = client.post(
        "/api/v1/procurement/suppliers/",
        {"code": f"SUP-{role.upper()}", "name": "Temp Supplier"},
        format="json",
    )
    assert sup_post.status_code == (201 if can_write_proc else 403)

    po_post = client.post(
        "/api/v1/procurement/purchase-orders/",
        {
            "supplier_id": str(supplier.id),
            "warehouse_id": str(wh.id),
            "lines": [{"product_id": str(oak.id), "quantity_ordered": "1.0000"}],
        },
        format="json",
    )
    assert po_post.status_code == (201 if can_write_proc else 403)


@pytest.mark.django_db
def test_procurement_cross_company_idor_blocked(proc_setup):
    supplier = proc_setup["supplier"]
    other_admin = User.objects.create_user(
        username="other_proc_admin",
        email="other_proc@other-co.test",
        full_name="Other Proc Admin",
        password=STRONG_PASSWORD,
        role=UserRole.ADMIN,
        company_code="OTHER_CO",
    )
    other_sup = Supplier.objects.create(
        company_code="OTHER_CO",
        code="SUP-EXT",
        name="External Supplier",
        created_by=other_admin,
    )
    client = APIClient()
    client.force_authenticate(user=other_admin)
    assert client.get(f"/api/v1/procurement/suppliers/{supplier.id}/").status_code == 404
    assert client.get(f"/api/v1/procurement/suppliers/{other_sup.id}/").status_code == 200


@pytest.mark.django_db
def test_admin_role_also_blocked_by_separation_of_duties(proc_setup):
    admin = proc_setup["users"][UserRole.ADMIN]
    wh = proc_setup["warehouse"]
    oak = proc_setup["oak"]
    supplier = proc_setup["supplier"]

    admin_client = APIClient()
    admin_client.force_authenticate(user=admin)

    req_resp = admin_client.post(
        "/api/v1/procurement/requisitions/",
        {
            "warehouse_id": str(wh.id),
            "reason": "Admin self-approval test",
            "lines": [{"product_id": str(oak.id), "quantity": "3.0000"}],
        },
        format="json",
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["id"]
    admin_client.post(f"/api/v1/procurement/requisitions/{req_id}/submit/")

    self_approve = admin_client.post(f"/api/v1/procurement/requisitions/{req_id}/approve/")
    assert self_approve.status_code == 403
    assert self_approve.json()["error"]["code"] == "separation_of_duties_violation"

    self_reject = admin_client.post(
        f"/api/v1/procurement/requisitions/{req_id}/reject/",
        {"reason": "Self reject attempt"},
        format="json",
    )
    assert self_reject.status_code == 403
    assert self_reject.json()["error"]["code"] == "separation_of_duties_violation"

    po_resp = admin_client.post(
        "/api/v1/procurement/purchase-orders/",
        {
            "supplier_id": str(supplier.id),
            "warehouse_id": str(wh.id),
            "lines": [{"product_id": str(oak.id), "quantity_ordered": "3.0000"}],
        },
        format="json",
    )
    assert po_resp.status_code == 201
    po_id = po_resp.json()["id"]

    self_issue = admin_client.post(f"/api/v1/procurement/purchase-orders/{po_id}/issue/")
    assert self_issue.status_code == 403
    assert self_issue.json()["error"]["code"] == "separation_of_duties_violation"
