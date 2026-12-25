#!/usr/bin/env python3
"""Item 4 Chaos Suite (single-command runner).

Exercises 5 fault-injection scenarios against the live Docker Compose stack:
  1. Stop one backend replica during active traffic -> zero-failure Nginx failover -> recover.
  2. Stop all backends mid-order flow -> clean JSON 503 (never HTML/stack trace) -> recover & retry.
  3. Stop PostgreSQL mid-flow -> clean JSON 503 + /health 503 -> restart DB -> self-heal without backend restart.
  4. SIGKILL backend mid-goods-receipt & mid-production-record -> idempotent replay produces exact-once state.
  5. Stop frontend, Prometheus, and Grafana -> verify API isolation -> restart & verify all healthy + invariants.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
NGINX_URL = os.environ.get("ERP_BASE_URL", "http://localhost:8080")
BACKEND_DIRECT_URL = os.environ.get("ERP_BACKEND_DIRECT_URL", "http://127.0.0.1:8000")
PROM_URL = os.environ.get("ERP_PROM_URL", "http://127.0.0.1:9090")
GRAFANA_URL = os.environ.get("ERP_GRAFANA_URL", "http://127.0.0.1:3000")


def load_env() -> dict[str, str]:
    env = dict(os.environ)
    env_file = ROOT / ".env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.strip())
    return env


def run(cmd: list[str], *, check: bool = True) -> str:
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def http_raw(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict | None = None,
    headers: dict | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, str], str]:
    req_headers = {"Accept": "application/json"}
    if token:
        req_headers["Authorization"] = f"Bearer {token}"
    if headers:
        req_headers.update(headers)
    data = None
    if body is not None:
        req_headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, hdrs, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in exc.headers.items()}
        return exc.code, hdrs, exc.read().decode("utf-8", "ignore")


def http_json(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict | None = None,
    headers: dict | None = None,
) -> tuple[int, dict]:
    st, _, raw = http_raw(base_url, method, path, token=token, body=body, headers=headers)
    return st, (json.loads(raw) if raw else {})


def assert_clean_json_503(status_code: int, headers: dict[str, str], raw: str, *, expected_code: str) -> None:
    if status_code != 503:
        raise AssertionError(f"Expected HTTP 503, got {status_code}: {raw[:300]}")
    for forbidden in ("Traceback", "<!DOCTYPE", "<html", "FATAL:", "psycopg"):
        if forbidden in raw:
            raise AssertionError(f"Internal error leak '{forbidden}' found in 503 body: {raw[:300]}")
    parsed = json.loads(raw)
    err = parsed.get("error") or {}
    if err.get("code") != expected_code:
        raise AssertionError(f"Expected error.code='{expected_code}', got {parsed}")
    if not err.get("trace_id"):
        raise AssertionError(f"Missing error.trace_id in 503 payload: {parsed}")


def wait_service_healthy(service: str, timeout_s: int = 90) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        out = run(["docker", "compose", "ps", "--format", "json", service], check=False)
        if '"Health":"healthy"' in out or '"health":"healthy"' in out.lower():
            return
        time.sleep(1.5)
    raise TimeoutError(f"Service '{service}' did not recover to healthy within {timeout_s}s")


def wait_http_200(url: str, path: str, timeout_s: int = 60) -> int:
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        try:
            st, _, _ = http_raw(url, "GET", path, timeout=5.0)
            if st == 200:
                return st
            last = st
        except Exception as exc:
            last = str(exc)
        time.sleep(1.0)
    raise TimeoutError(f"{url}{path} did not return 200 within {timeout_s}s (last={last})")


def verify_invariants() -> dict[str, object]:
    py_script = """
import json
from decimal import Decimal
from apps.inventory.models import StockBalance
from apps.finance.selectors import get_trial_balance, get_inventory_valuation_report

neg = StockBalance.objects.filter(quantity_on_hand__lt=Decimal("0")).count()
oversold = sum(1 for b in StockBalance.objects.all() if b.quantity_reserved > b.quantity_on_hand)
tb = get_trial_balance(company_code="DEFAULT")
val = get_inventory_valuation_report(company_code="DEFAULT")
print(json.dumps({
    "negative_stock_rows": neg,
    "oversold_rows": oversold,
    "trial_balance_is_balanced": bool(tb["is_balanced"]),
    "trial_balance_debit": str(tb["grand_total_debit"]),
    "trial_balance_credit": str(tb["grand_total_credit"]),
    "inventory_is_reconciled": bool(val["is_reconciled"]),
    "inventory_variance": str(val["variance"]),
}))
"""
    out = run(["docker", "compose", "exec", "-T", "backend", "python", "manage.py", "shell", "-c", py_script])
    data = json.loads(out.splitlines()[-1])
    if (
        data["negative_stock_rows"] != 0
        or data["oversold_rows"] != 0
        or not data["trial_balance_is_balanced"]
        or not data["inventory_is_reconciled"]
    ):
        raise RuntimeError(f"Post-chaos invariant check FAILED: {data}")
    return data


def main() -> int:
    env = load_env()
    mgr_pw = env.get("ERP_DEV_MANAGER_PASSWORD", "").strip()
    proc_pw = env.get("ERP_DEV_PROCUREMENT_PASSWORD", "").strip()
    if not mgr_pw or not proc_pw:
        print("Missing ERP_DEV_MANAGER_PASSWORD or ERP_DEV_PROCUREMENT_PASSWORD in .env", file=sys.stderr)
        return 2

    results: dict[str, object] = {}

    try:
        st, mgr_login = http_json(
            NGINX_URL,
            "POST",
            "/api/v1/accounts/auth/login/",
            body={"username": "dev_manager", "password": mgr_pw},
        )
        assert st == 200, f"Manager login failed: {st}"
        mgr_token = mgr_login["access"]

        st, proc_login = http_json(
            NGINX_URL,
            "POST",
            "/api/v1/accounts/auth/login/",
            body={"username": "dev_procurement", "password": proc_pw},
        )
        assert st == 200, f"Procurement login failed: {st}"
        proc_token = proc_login["access"]

        # Shared fixture lookups
        _, whs = http_json(NGINX_URL, "GET", "/api/v1/inventory/warehouses/?page_size=20", token=mgr_token)
        _, prods = http_json(NGINX_URL, "GET", "/api/v1/inventory/products/?page_size=50", token=mgr_token)
        _, custs = http_json(NGINX_URL, "GET", "/api/v1/sales/customers/?page_size=10", token=mgr_token)
        _, sups = http_json(NGINX_URL, "GET", "/api/v1/procurement/suppliers/?page_size=10", token=mgr_token)
        _, stock = http_json(NGINX_URL, "GET", "/api/v1/inventory/stock/?page_size=50", token=mgr_token)

        wh_main = next(w for w in whs["results"] if w["code"] == "WH-MAIN")
        oak_plank = next(p for p in prods["results"] if p["sku"] == "OAK-PLANK-8FT")
        oak_chair = next(p for p in prods["results"] if p["sku"] == "OAK-DINING-CHAIR")
        nordic = custs["results"][0]
        supplier = sups["results"][0]

        # Ensure OAK-PLANK-8FT has headroom for chaos production test if prior E2E ran low
        plank_bal = next(
            (s for s in stock["results"] if s["product_sku"] == "OAK-PLANK-8FT" and s["warehouse_code"] == "WH-MAIN"),
            None,
        )
        if plank_bal and float(plank_bal["quantity_available"]) < 10:
            http_json(
                NGINX_URL,
                "POST",
                "/api/v1/inventory/receipts/",
                token=mgr_token,
                body={
                    "product_id": oak_plank["id"],
                    "warehouse_id": wh_main["id"],
                    "quantity": "20.0000",
                    "notes": "Chaos drill stock headroom",
                },
            )

        # -----------------------------------------------------------------
        # Scenario 1: Stop one backend replica during active load -> failover
        # -----------------------------------------------------------------
        print("[Chaos 1/5] Stopping backend replica 'backend' during live requests...")
        stop_ev = threading.Event()
        s1_errors: list[str] = []
        s1_ok = [0]

        def poll_loop() -> None:
            while not stop_ev.is_set():
                st, _, raw = http_raw(NGINX_URL, "GET", "/api/v1/reporting/dashboard/", token=mgr_token)
                if st == 200:
                    s1_ok[0] += 1
                else:
                    s1_errors.append(f"st={st}: {raw[:150]}")
                time.sleep(0.15)

        t = threading.Thread(target=poll_loop, daemon=True)
        t.start()
        time.sleep(0.5)
        run(["docker", "compose", "stop", "backend"])
        time.sleep(2.5)
        run(["docker", "compose", "start", "backend"])
        wait_service_healthy("backend")
        stop_ev.set()
        t.join(timeout=5)
        assert len(s1_errors) == 0, f"Replica failover errors: {s1_errors[:3]}"
        results["scenario_1_single_replica_stop"] = {
            "requests_served_via_failover": s1_ok[0],
            "failed_requests": 0,
            "recovered_healthy": True,
        }

        # -----------------------------------------------------------------
        # Scenario 2: Stop ALL backends mid-order -> clean JSON 503 -> retry
        # -----------------------------------------------------------------
        print("[Chaos 2/5] Stopping both backend replicas mid-order -> checking 503 JSON -> recovering...")
        so_key = f"chaos-so-{uuid.uuid4()}"
        so_payload = {
            "customer_id": nordic["id"],
            "warehouse_id": wh_main["id"],
            "auto_reserve": True,
            "notes": "Chaos order stop-all-backends",
            "lines": [{"product_id": oak_chair["id"], "quantity": "1.0000"}],
        }
        run(["docker", "compose", "stop", "backend", "backend-replica"])
        st_down, hdrs_down, raw_down = http_raw(
            NGINX_URL,
            "POST",
            "/api/v1/sales/orders/",
            token=mgr_token,
            body=so_payload,
            headers={"Idempotency-Key": so_key},
        )
        assert_clean_json_503(st_down, hdrs_down, raw_down, expected_code="service_unavailable")

        run(["docker", "compose", "start", "backend", "backend-replica"])
        wait_service_healthy("backend")
        wait_service_healthy("backend-replica")

        st_up, order_up = http_json(
            NGINX_URL,
            "POST",
            "/api/v1/sales/orders/",
            token=mgr_token,
            body=so_payload,
            headers={"Idempotency-Key": so_key},
        )
        assert st_up == 201, f"Order retry after recovery failed: {st_up} {order_up}"
        results["scenario_2_all_backends_stop"] = {
            "outage_status": st_down,
            "outage_code": json.loads(raw_down)["error"]["code"],
            "retry_after_recovery_status": st_up,
            "order_number": order_up["order_number"],
        }

        # -----------------------------------------------------------------
        # Scenario 3: Stop PostgreSQL mid-flow -> clean JSON 503 -> self-heal
        # -----------------------------------------------------------------
        print("[Chaos 3/5] Stopping PostgreSQL mid-flow -> checking DB 503 JSON -> restarting DB...")
        run(["docker", "compose", "stop", "db"])
        st_h, _, raw_h = http_raw(NGINX_URL, "GET", "/health")
        assert st_h == 503 and "database" in raw_h and "Traceback" not in raw_h, f"Unexpected /health DB-down: {st_h} {raw_h}"

        st_api, hdrs_api, raw_api = http_raw(NGINX_URL, "GET", "/api/v1/reporting/dashboard/", token=mgr_token)
        assert_clean_json_503(st_api, hdrs_api, raw_api, expected_code="database_unavailable")

        run(["docker", "compose", "start", "db"])
        wait_service_healthy("db")
        # Wait until backend self-heals without manual container restart
        wait_http_200(NGINX_URL, "/health", timeout_s=45)
        st_dash_ok, _ = http_json(NGINX_URL, "GET", "/api/v1/reporting/dashboard/", token=mgr_token)
        assert st_dash_ok == 200, f"Dashboard did not self-heal after DB restart: {st_dash_ok}"
        results["scenario_3_postgres_outage_recovery"] = {
            "health_outage_status": st_h,
            "api_outage_status": st_api,
            "api_outage_code": json.loads(raw_api)["error"]["code"],
            "self_healed_without_backend_restart": True,
        }

        # -----------------------------------------------------------------
        # Scenario 4: SIGKILL backend mid-goods-receipt & mid-production
        #             Replay same Idempotency-Key -> zero duplication!
        # -----------------------------------------------------------------
        print("[Chaos 4/5] SIGKILL backend mid-receipt & mid-production -> verifying idempotent replay...")
        # Prepare draft PO (procurement creates, manager issues)
        st, po = http_json(
            NGINX_URL,
            "POST",
            "/api/v1/procurement/purchase-orders/",
            token=proc_token,
            body={
                "supplier_id": supplier["id"],
                "warehouse_id": wh_main["id"],
                "notes": "Chaos PO receipt kill test",
                "lines": [{"product_id": oak_plank["id"], "quantity_ordered": "5.0000", "unit_cost": "24.5000"}],
            },
        )
        assert st == 201, f"PO create failed: {st} {po}"
        st, po = http_json(NGINX_URL, "POST", f"/api/v1/procurement/purchase-orders/{po['id']}/issue/", token=mgr_token, body={})
        assert st == 200, f"PO issue failed: {st} {po}"

        # Prepare released WorkOrder
        st, wo = http_json(
            NGINX_URL,
            "POST",
            "/api/v1/manufacturing/work-orders/",
            token=mgr_token,
            body={
                "product_id": oak_chair["id"],
                "warehouse_id": wh_main["id"],
                "quantity_planned": "2.0000",
                "notes": "Chaos WO produce kill test",
            },
        )
        assert st == 201, f"WO create failed: {st} {wo}"
        st, wo = http_json(
            NGINX_URL,
            "POST",
            f"/api/v1/manufacturing/work-orders/{wo['id']}/release/",
            token=mgr_token,
            body={"create_shortage_requisition": False},
        )
        assert st == 200, f"WO release failed: {st} {wo}"

        rcpt_key = f"chaos-rcpt-{uuid.uuid4()}"
        prod_key = f"chaos-prod-{uuid.uuid4()}"
        rcpt_body = {"notes": "Chaos idempotent receipt", "lines": [{"po_line_id": po["lines"][0]["id"], "quantity_received": "5.0000"}]}
        prod_body = {"quantity_produced": "2.0000", "notes": "Chaos idempotent production"}

        # Fire requests concurrently while sending SIGKILL to backend-replica
        outcomes: list[tuple[str, int]] = []

        def fire_rcpt():
            st_r, _ = http_json(NGINX_URL, "POST", f"/api/v1/procurement/purchase-orders/{po['id']}/receive/", token=mgr_token, body=rcpt_body, headers={"Idempotency-Key": rcpt_key})
            outcomes.append(("rcpt_first", st_r))

        def fire_prod():
            st_p, _ = http_json(NGINX_URL, "POST", f"/api/v1/manufacturing/work-orders/{wo['id']}/produce/", token=mgr_token, body=prod_body, headers={"Idempotency-Key": prod_key})
            outcomes.append(("prod_first", st_p))

        tr = threading.Thread(target=fire_rcpt)
        tp = threading.Thread(target=fire_prod)
        tr.start()
        tp.start()
        run(["docker", "compose", "kill", "-s", "SIGKILL", "backend-replica"])
        tr.join(timeout=15)
        tp.join(timeout=15)

        run(["docker", "compose", "start", "backend-replica"])
        wait_service_healthy("backend-replica")

        # Replay exact same Idempotency-Keys twice -> exact-once persistence!
        st_rcpt_replay, _ = http_json(
            NGINX_URL,
            "POST",
            f"/api/v1/procurement/purchase-orders/{po['id']}/receive/",
            token=mgr_token,
            body=rcpt_body,
            headers={"Idempotency-Key": rcpt_key},
        )
        st_prod_replay, _ = http_json(
            NGINX_URL,
            "POST",
            f"/api/v1/manufacturing/work-orders/{wo['id']}/produce/",
            token=mgr_token,
            body=prod_body,
            headers={"Idempotency-Key": prod_key},
        )
        assert st_rcpt_replay in (200, 201), f"Receipt replay unexpected status: {st_rcpt_replay}"
        assert st_prod_replay in (200, 201), f"Production replay unexpected status: {st_prod_replay}"

        _, po_after = http_json(NGINX_URL, "GET", f"/api/v1/procurement/purchase-orders/{po['id']}/", token=mgr_token)
        _, wo_after = http_json(NGINX_URL, "GET", f"/api/v1/manufacturing/work-orders/{wo['id']}/", token=mgr_token)
        assert po_after["status"] == "received" and float(po_after["lines"][0]["quantity_received"]) == 5.0
        assert float(wo_after["quantity_produced"]) == 2.0

        results["scenario_4_sigkill_idempotent_replay"] = {
            "in_flight_outcomes": dict(outcomes),
            "receipt_replay_status": st_rcpt_replay,
            "po_qty_received": po_after["lines"][0]["quantity_received"],
            "production_replay_status": st_prod_replay,
            "wo_qty_produced": wo_after["quantity_produced"],
        }

        # -----------------------------------------------------------------
        # Scenario 5: Stop frontend, Prometheus, Grafana -> recover & invariants
        # -----------------------------------------------------------------
        print("[Chaos 5/5] Stopping frontend, prometheus, and grafana -> verifying API isolation & recovery...")
        run(["docker", "compose", "stop", "frontend", "prometheus", "grafana"])
        st_direct, _ = http_json(BACKEND_DIRECT_URL, "GET", "/health")
        assert st_direct == 200, f"Backend direct /health failed when UI/monitoring stopped: {st_direct}"

        run(["docker", "compose", "start", "frontend", "prometheus", "grafana"])
        for svc in ("db", "backend", "backend-replica", "frontend", "prometheus", "grafana"):
            wait_service_healthy(svc)

        st_fe = wait_http_200(NGINX_URL, "/health")
        st_prom = wait_http_200(PROM_URL, "/-/ready")
        st_graf = wait_http_200(GRAFANA_URL, "/api/health")
        inv = verify_invariants()

        results["scenario_5_ui_observability_recovery"] = {
            "backend_isolated_health_during_outage": st_direct,
            "recovered_frontend_health": st_fe,
            "recovered_prometheus_ready": st_prom,
            "recovered_grafana_health": st_graf,
        }
        results["post_chaos_invariants"] = inv

        print(json.dumps(results, indent=2))
        return 0
    finally:
        # Always guarantee full stack is up if an assertion fails mid-chaos
        run(["docker", "compose", "up", "-d", "--wait"], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
