"""Unit, BOM cycle/explosion, costing, shortage, RBAC, and IDOR tests for manufacturing."""
from decimal import Decimal

from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient, APIRequestFactory

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryTransaction, ProductType, StockBalance, TransactionType
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.manufacturing.models import BillOfMaterials, WorkOrder, WorkOrderStatus
from apps.manufacturing.permissions import ManufacturingPermission
from apps.manufacturing.services import (
    BOMCycleError,
    InvalidWorkOrderTransitionError,
    activate_bom,
    cancel_work_order,
    complete_work_order,
    create_bom,
    explode_bom_requirements,
    release_work_order,
)
from apps.procurement.models import PurchaseRequisition, PurchaseRequisitionStatus

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture
def mfg_setup(db):
    users = {
        role: User.objects.create_user(
            username=f"mfg_{role}",
            email=f"mfg_{role}@apex-erp.test",
            full_name=f"Mfg {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
        for role in UserRole.values
    }
    wh_user = users[UserRole.WAREHOUSE]
    prod_user = users[UserRole.PRODUCTION]

    wh = create_warehouse(actor=wh_user, code="WH-MFG", name="Assembly Floor")
    oak = create_product(
        actor=wh_user,
        sku="OAK-PLANK",
        name="Oak Plank",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("20.0000"),
    )
    screws = create_product(
        actor=wh_user,
        sku="SCREW-PACK",
        name="Screw Pack",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("5.0000"),
    )
    frame = create_product(
        actor=wh_user,
        sku="CHAIR-FRAME",
        name="Oak Chair Frame Sub-Assembly",
        product_type=ProductType.COMPONENT,
        unit_cost=Decimal("45.0000"),
    )
    chair = create_product(
        actor=wh_user,
        sku="OAK-CHAIR",
        name="Finished Oak Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("80.0000"),
        unit_price=Decimal("199.95"),
    )

    record_stock_receipt(actor=wh_user, product=oak, warehouse=wh, quantity=Decimal("30.0000"))
    record_stock_receipt(actor=wh_user, product=screws, warehouse=wh, quantity=Decimal("10.0000"))

    return {
        "users": users,
        "warehouse": wh,
        "oak": oak,
        "screws": screws,
        "frame": frame,
        "chair": chair,
        "prod_user": prod_user,
    }


@pytest.mark.django_db
def test_bom_versioning_cycle_detection_and_multilevel_explosion(mfg_setup):
    prod_user = mfg_setup["prod_user"]
    oak = mfg_setup["oak"]
    screws = mfg_setup["screws"]
    frame = mfg_setup["frame"]
    chair = mfg_setup["chair"]

    client = APIClient()
    client.force_authenticate(user=prod_user)

    # 1. Self-cycle A -> A rejected.
    self_cycle = client.post(
        "/api/v1/manufacturing/boms/",
        {
            "product_id": str(frame.id),
            "lines": [{"component_id": str(frame.id), "quantity_per_unit": "1.0000"}],
        },
        format="json",
    )
    assert self_cycle.status_code == 400
    assert self_cycle.json()["error"]["code"] == "bom_cycle_detected"

    # 2. Sub-assembly BOM: CHAIR-FRAME uses 2 OAK-PLANK + 1 SCREW-PACK.
    frame_bom = create_bom(
        actor=prod_user,
        product_id=frame.id,
        lines=[
            {"component_id": oak.id, "quantity_per_unit": Decimal("2.0000")},
            {"component_id": screws.id, "quantity_per_unit": Decimal("1.0000")},
        ],
    )
    assert frame_bom.version == 1
    assert frame_bom.is_active is True

    # 3. Finished-good BOM v1: OAK-CHAIR uses 1 CHAIR-FRAME + 1 SCREW-PACK.
    chair_bom_v1 = create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[
            {"component_id": frame.id, "quantity_per_unit": Decimal("1.0000")},
            {"component_id": screws.id, "quantity_per_unit": Decimal("1.0000")},
        ],
    )
    assert chair_bom_v1.version == 1

    # 4. Indirect cycle OAK-PLANK? No, sub-assembly BOM on a new version of frame containing chair
    #    creates CHAIR-FRAME -> OAK-CHAIR -> CHAIR-FRAME cycle!
    with pytest.raises(BOMCycleError):
        create_bom(
            actor=prod_user,
            product_id=frame.id,
            lines=[{"component_id": chair.id, "quantity_per_unit": Decimal("1.0000")}],
        )

    # 5. Multi-level explosion for 3 OAK-CHAIRs:
    #    3 * (1 CHAIR-FRAME + 1 SCREW-PACK) = 3 * (2 OAK-PLANK + 1 SCREW-PACK) + 3 SCREW-PACK
    #    = 6 OAK-PLANK (6 * 20 = 120) + 6 SCREW-PACK (6 * 5 = 30) -> total cost 150.0000.
    explode_resp = client.get(
        f"/api/v1/manufacturing/boms/{chair_bom_v1.id}/explode/?quantity=3.0000"
    )
    assert explode_resp.status_code == 200
    exp_body = explode_resp.json()
    by_sku = {r["sku"]: r["total_quantity"] for r in exp_body["raw_materials"]}
    assert by_sku == {"OAK-PLANK": "6.0000", "SCREW-PACK": "6.0000"}
    assert exp_body["estimated_total_cost"] == "150.0000"

    # 6. BOM versioning: creating v2 deactivates v1; activating v1 deactivates v2.
    chair_bom_v2 = create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("3.0000")}],
    )
    assert chair_bom_v2.version == 2
    chair_bom_v1.refresh_from_db()
    assert chair_bom_v1.is_active is False
    assert BillOfMaterials.objects.filter(product=chair, is_active=True).count() == 1

    act_resp = client.post(f"/api/v1/manufacturing/boms/{chair_bom_v1.id}/activate/")
    assert act_resp.status_code == 200
    chair_bom_v2.refresh_from_db()
    assert chair_bom_v2.is_active is False
    assert explode_bom_requirements(
        company_code="DEFAULT", product=chair, quantity=Decimal("1.0000")
    )["bom_version"] == 1


@pytest.mark.django_db
def test_work_order_shortage_all_or_nothing_and_shortage_requisition(mfg_setup):
    prod_user = mfg_setup["prod_user"]
    wh = mfg_setup["warehouse"]
    oak = mfg_setup["oak"]
    screws = mfg_setup["screws"]
    chair = mfg_setup["chair"]

    # BOM: 1 chair needs 5 OAK-PLANK + 4 SCREW-PACK.
    # For 4 chairs: needs 20 OAK-PLANK (30 available) + 16 SCREW-PACK (10 available -> short 6).
    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[
            {"component_id": oak.id, "quantity_per_unit": Decimal("5.0000")},
            {"component_id": screws.id, "quantity_per_unit": Decimal("4.0000")},
        ],
    )

    client = APIClient()
    client.force_authenticate(user=prod_user)
    wo_resp = client.post(
        "/api/v1/manufacturing/work-orders/",
        {
            "product_id": str(chair.id),
            "warehouse_id": str(wh.id),
            "quantity_planned": "4.0000",
        },
        format="json",
    )
    assert wo_resp.status_code == 201
    wo_id = wo_resp.json()["id"]

    # Release fails with 409 material_shortage, lists shortage, creates draft PR,
    # and leaves ZERO reservations on OAK-PLANK (all-or-nothing!).
    rel_resp = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/release/",
        {"create_shortage_requisition": True},
        format="json",
    )
    assert rel_resp.status_code == 409
    err = rel_resp.json()["error"]
    assert err["code"] == "material_shortage"
    assert len(err["details"]["shortages"]) == 1
    assert err["details"]["shortages"][0]["sku"] == "SCREW-PACK"
    assert err["details"]["shortages"][0]["shortage_quantity"] == "6.0000"

    req_id = err["details"]["suggested_requisition_id"]
    assert req_id is not None
    req = PurchaseRequisition.objects.get(id=req_id)
    assert req.status == PurchaseRequisitionStatus.DRAFT
    assert req.lines.first().quantity == Decimal("6.0000")

    # Verify OAK-PLANK was NOT partially reserved and WO stays PLANNED.
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("0")
    assert WorkOrder.objects.get(id=wo_id).status == WorkOrderStatus.PLANNED


@pytest.mark.django_db
def test_work_order_lifecycle_cost_snapshot_partial_production_and_audit(mfg_setup):
    prod_user = mfg_setup["prod_user"]
    wh = mfg_setup["warehouse"]
    oak = mfg_setup["oak"]
    screws = mfg_setup["screws"]
    chair = mfg_setup["chair"]

    # BOM: 1 chair = 3 OAK-PLANK ($20) + 2 SCREW-PACK ($5) => $70.0000 estimated unit cost.
    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[
            {"component_id": oak.id, "quantity_per_unit": Decimal("3.0000")},
            {"component_id": screws.id, "quantity_per_unit": Decimal("2.0000")},
        ],
    )

    client = APIClient()
    client.force_authenticate(user=prod_user)
    wo_resp = client.post(
        "/api/v1/manufacturing/work-orders/",
        {
            "product_id": str(chair.id),
            "warehouse_id": str(wh.id),
            "quantity_planned": "4.0000",
        },
        format="json",
    )
    assert wo_resp.status_code == 201
    wo_data = wo_resp.json()
    wo_id = wo_data["id"]
    assert wo_data["estimated_unit_cost"] == "70.0000"
    assert AuditLog.objects.filter(
        action="manufacturing.work_order_created", target_id=wo_id
    ).exists()

    # Mutating raw material catalog unit_cost AFTER WO creation must NOT affect WO snapshot!
    oak.unit_cost = Decimal("99.0000")
    oak.save(update_fields=["unit_cost"])

    # Release WO -> reserves 12 OAK-PLANK + 8 SCREW-PACK.
    rel = client.post(f"/api/v1/manufacturing/work-orders/{wo_id}/release/", {}, format="json")
    assert rel.status_code == 200
    assert rel.json()["status"] == WorkOrderStatus.RELEASED
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("12")
    assert StockBalance.objects.get(product=screws, warehouse=wh).quantity_reserved == Decimal("8")
    assert AuditLog.objects.filter(
        action="manufacturing.work_order_released", target_id=wo_id
    ).exists()

    # Partial production: produce 1 of 4 -> IN_PROGRESS, consumes 3 OAK + 2 SCREW, cost = 70.0000.
    p1 = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
        {"quantity_produced": "1.0000", "notes": "Batch 1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="wo-prod-1",
    )
    assert p1.status_code == 201
    assert p1.json()["unit_cost_computed"] == "70.0000"
    assert WorkOrder.objects.get(id=wo_id).status == WorkOrderStatus.IN_PROGRESS
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_on_hand == Decimal("1")

    # Idempotent replay returns exact same record and does NOT double-credit stock.
    p1_replay = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
        {"quantity_produced": "1.0000", "notes": "Batch 1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="wo-prod-1",
    )
    assert p1_replay.status_code == 201
    assert p1_replay.json()["id"] == p1.json()["id"]
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_on_hand == Decimal("1")

    # Idempotency conflict (same key, different payload) -> 409.
    p1_conflict = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
        {"quantity_produced": "2.0000", "notes": "Batch 1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="wo-prod-1",
    )
    assert p1_conflict.status_code == 409

    # Over-production (4 > remaining 3) -> 409 over_production_not_allowed.
    over = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
        {"quantity_produced": "4.0000"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="wo-prod-over",
    )
    assert over.status_code == 409
    assert over.json()["error"]["code"] == "over_production_not_allowed"

    # Produce remaining 3 -> auto-transitions to COMPLETED!
    p2 = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
        {"quantity_produced": "3.0000", "notes": "Final batch"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="wo-prod-2",
    )
    assert p2.status_code == 201
    wo = WorkOrder.objects.get(id=wo_id)
    assert wo.status == WorkOrderStatus.COMPLETED
    assert wo.quantity_produced == Decimal("4.0000")
    assert wo.actual_unit_cost == Decimal("70.0000")
    assert wo.total_consumed_cost == Decimal("280.0000")

    # Verify inventory balances & finished-good ledger unit cost.
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal("18")
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("0")
    assert StockBalance.objects.get(product=screws, warehouse=wh).quantity_on_hand == Decimal("2")
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_on_hand == Decimal("4")

    fg_receipt = InventoryTransaction.objects.filter(
        product=chair, transaction_type=TransactionType.RECEIPT
    ).first()
    assert fg_receipt.unit_cost == Decimal("70.0000")

    assert AuditLog.objects.filter(
        action="manufacturing.production_recorded", target_id=wo_id
    ).exists()
    assert AuditLog.objects.filter(
        action="manufacturing.work_order_completed", target_id=wo_id
    ).exists()


@pytest.mark.django_db
def test_work_order_cancel_and_manual_complete_release_reservations(mfg_setup):
    prod_user = mfg_setup["prod_user"]
    wh = mfg_setup["warehouse"]
    oak = mfg_setup["oak"]
    chair = mfg_setup["chair"]

    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("2.0000")}],
    )
    client = APIClient()
    client.force_authenticate(user=prod_user)

    # Released -> Cancelled releases reservations and writes audit entry.
    wo1_id = client.post(
        "/api/v1/manufacturing/work-orders/",
        {"product_id": str(chair.id), "warehouse_id": str(wh.id), "quantity_planned": "5.0000"},
        format="json",
    ).json()["id"]
    client.post(f"/api/v1/manufacturing/work-orders/{wo1_id}/release/", {}, format="json")
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("10")

    cancel_resp = client.post(
        f"/api/v1/manufacturing/work-orders/{wo1_id}/cancel/",
        {"reason": "Order cancelled"},
        format="json",
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == WorkOrderStatus.CANCELLED
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("0")
    assert AuditLog.objects.filter(
        action="manufacturing.work_order_cancelled", target_id=wo1_id
    ).exists()

    with pytest.raises(InvalidWorkOrderTransitionError):
        release_work_order(actor=prod_user, work_order=WorkOrder.objects.get(id=wo1_id))

    # IN_PROGRESS -> manual complete releases remaining unused component reservation.
    wo2_id = client.post(
        "/api/v1/manufacturing/work-orders/",
        {"product_id": str(chair.id), "warehouse_id": str(wh.id), "quantity_planned": "4.0000"},
        format="json",
    ).json()["id"]
    client.post(f"/api/v1/manufacturing/work-orders/{wo2_id}/release/", {}, format="json")
    client.post(
        f"/api/v1/manufacturing/work-orders/{wo2_id}/produce/",
        {"quantity_produced": "1.0000"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="wo2-p1",
    )
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("6")

    comp_resp = client.post(f"/api/v1/manufacturing/work-orders/{wo2_id}/complete/")
    assert comp_resp.status_code == 200
    assert comp_resp.json()["status"] == WorkOrderStatus.COMPLETED
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("0")

    wo2 = WorkOrder.objects.get(id=wo2_id)
    with pytest.raises(InvalidWorkOrderTransitionError):
        cancel_work_order(actor=prod_user, work_order=wo2)
    with pytest.raises(InvalidWorkOrderTransitionError):
        complete_work_order(actor=prod_user, work_order=wo2)


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_manufacturing_role_matrix_and_cross_company_idor(mfg_setup, role):
    prod_user = mfg_setup["prod_user"]
    wh = mfg_setup["warehouse"]
    oak = mfg_setup["oak"]
    chair = mfg_setup["chair"]

    bom = create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("2.0000")}],
    )

    client = APIClient()
    assert client.get("/api/v1/manufacturing/boms/").status_code == 401

    client.force_authenticate(user=mfg_setup["users"][role])
    can_read = role != UserRole.SALES
    can_write = role in (UserRole.PRODUCTION, UserRole.MANAGER, UserRole.ADMIN)

    assert client.get("/api/v1/manufacturing/boms/").status_code == (200 if can_read else 403)
    assert client.get("/api/v1/manufacturing/work-orders/").status_code == (
        200 if can_read else 403
    )
    assert client.get("/api/v1/manufacturing/production-records/").status_code == (
        200 if can_read else 403
    )

    wo_post = client.post(
        "/api/v1/manufacturing/work-orders/",
        {"product_id": str(chair.id), "warehouse_id": str(wh.id), "quantity_planned": "1.0000"},
        format="json",
    )
    assert wo_post.status_code == (201 if can_write else 403)

    # Cross-company IDOR check.
    if role == UserRole.ADMIN:
        other_admin = User.objects.create_user(
            username="other_mfg_admin",
            email="other_mfg@other-co.test",
            full_name="Other Mfg Admin",
            password=STRONG_PASSWORD,
            role=UserRole.ADMIN,
            company_code="OTHER_CO",
        )
        other_client = APIClient()
        other_client.force_authenticate(user=other_admin)
        assert other_client.get(f"/api/v1/manufacturing/boms/{bom.id}/").status_code == 404
        assert (
            other_client.post(f"/api/v1/manufacturing/boms/{bom.id}/activate/").status_code == 404
        )
        assert (
            other_client.get(
                f"/api/v1/manufacturing/boms/{bom.id}/explode/?quantity=1.0000"
            ).status_code
            == 404
        )
        assert activate_bom(actor=prod_user, bom=bom).is_active is True


@pytest.mark.django_db
def test_manufacturing_permission_direct_object_and_method_guards(mfg_setup):
    perm = ManufacturingPermission()
    factory = APIRequestFactory()
    prod_user = mfg_setup["prod_user"]
    bom = create_bom(
        actor=prod_user,
        product_id=mfg_setup["chair"].id,
        lines=[{"component_id": mfg_setup["oak"].id, "quantity_per_unit": Decimal("2.0000")}],
    )

    unsafe_req = factory.delete("/api/v1/manufacturing/boms/")
    unsafe_req.user = prod_user
    assert perm.has_permission(unsafe_req, SimpleNamespace()) is False

    read_req = factory.get("/api/v1/manufacturing/boms/")
    read_req.user = prod_user
    assert perm.has_object_permission(read_req, SimpleNamespace(), bom) is True
    assert (
        perm.has_object_permission(
            read_req,
            SimpleNamespace(),
            SimpleNamespace(company_code="OTHER_CO"),
        )
        is False
    )
    assert perm.has_object_permission(unsafe_req, SimpleNamespace(), bom) is False


@pytest.mark.django_db
def test_cancel_work_order_after_partial_production_releases_only_unconsumed_remainder(mfg_setup):
    prod_user = mfg_setup["prod_user"]
    wh = mfg_setup["warehouse"]
    oak = mfg_setup["oak"]
    screws = mfg_setup["screws"]
    chair = mfg_setup["chair"]

    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[
            {"component_id": oak.id, "quantity_per_unit": Decimal("3.0000")},
            {"component_id": screws.id, "quantity_per_unit": Decimal("2.0000")},
        ],
    )
    client = APIClient()
    client.force_authenticate(user=prod_user)

    wo_id = client.post(
        "/api/v1/manufacturing/work-orders/",
        {"product_id": str(chair.id), "warehouse_id": str(wh.id), "quantity_planned": "4.0000"},
        format="json",
    ).json()["id"]
    client.post(f"/api/v1/manufacturing/work-orders/{wo_id}/release/", {}, format="json")

    # Opening stock: 30 oak, 10 screws. Reserved: 12 oak, 8 screws.
    # Produce 1 of 4 -> consumes 3 oak, 2 screws; unconsumed remainder reserved: 9 oak, 6 screws.
    p1 = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
        {"quantity_produced": "1.0000", "notes": "Partial run"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="cancel-partial-1",
    )
    assert p1.status_code == 201
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal(
        "9.0000"
    )
    assert StockBalance.objects.get(product=screws, warehouse=wh).quantity_reserved == Decimal(
        "6.0000"
    )

    cancel_resp = client.post(
        f"/api/v1/manufacturing/work-orders/{wo_id}/cancel/",
        {"reason": "Stop after 1 unit"},
        format="json",
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == WorkOrderStatus.CANCELLED

    oak_bal = StockBalance.objects.get(product=oak, warehouse=wh)
    screws_bal = StockBalance.objects.get(product=screws, warehouse=wh)
    chair_bal = StockBalance.objects.get(product=chair, warehouse=wh)
    assert oak_bal.quantity_on_hand == Decimal("27.0000")
    assert oak_bal.quantity_reserved == Decimal("0.0000")
    assert oak_bal.quantity_available == Decimal("27.0000")
    assert screws_bal.quantity_on_hand == Decimal("8.0000")
    assert screws_bal.quantity_reserved == Decimal("0.0000")
    assert chair_bal.quantity_on_hand == Decimal("1.0000")

    release_txs = InventoryTransaction.objects.filter(
        reference_type="manufacturing.WorkOrder",
        reference_id=wo_id,
        transaction_type=TransactionType.RELEASE,
    )
    released_totals = {tx.product_id: -tx.reserved_delta for tx in release_txs}
    assert released_totals[oak.id] == Decimal("9.0000")
    assert released_totals[screws.id] == Decimal("6.0000")


@pytest.mark.django_db
def test_many_partial_production_runs_consume_exact_required_quantity_without_drift(mfg_setup):
    prod_user = mfg_setup["prod_user"]
    wh = mfg_setup["warehouse"]
    oak = mfg_setup["oak"]
    screws = mfg_setup["screws"]
    chair = mfg_setup["chair"]

    # Non-evenly-divisible ratios per partial batch: 1.0000 oak & 0.3333 screws over planned 3.0000.
    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[
            {"component_id": oak.id, "quantity_per_unit": Decimal("1.0000")},
            {"component_id": screws.id, "quantity_per_unit": Decimal("0.3333")},
        ],
    )
    client = APIClient()
    client.force_authenticate(user=prod_user)

    wo_id = client.post(
        "/api/v1/manufacturing/work-orders/",
        {"product_id": str(chair.id), "warehouse_id": str(wh.id), "quantity_planned": "3.0000"},
        format="json",
    ).json()["id"]
    client.post(f"/api/v1/manufacturing/work-orders/{wo_id}/release/", {}, format="json")

    # 10 partial runs summing to 3.0000 (none divides evenly by 3).
    batches = [Decimal("0.3000")] * 9 + [Decimal("0.3000")]
    for idx, batch_qty in enumerate(batches, start=1):
        resp = client.post(
            f"/api/v1/manufacturing/work-orders/{wo_id}/produce/",
            {"quantity_produced": str(batch_qty), "notes": f"Batch {idx}"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"drift-check-{idx}",
        )
        assert resp.status_code == 201

    wo = WorkOrder.objects.get(id=wo_id)
    assert wo.status == WorkOrderStatus.COMPLETED
    assert wo.quantity_produced == Decimal("3.0000")

    comps = {c.component_id: c for c in wo.components.all()}
    assert comps[oak.id].quantity_consumed == comps[oak.id].quantity_required == Decimal("3.0000")
    assert comps[oak.id].quantity_reserved == Decimal("0.0000")
    assert (
        comps[screws.id].quantity_consumed
        == comps[screws.id].quantity_required
        == Decimal("0.9999")
    )
    assert comps[screws.id].quantity_reserved == Decimal("0.0000")

    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal(
        "27.0000"
    )
    assert StockBalance.objects.get(product=screws, warehouse=wh).quantity_on_hand == Decimal(
        "9.0001"
    )
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_on_hand == Decimal(
        "3.0000"
    )
