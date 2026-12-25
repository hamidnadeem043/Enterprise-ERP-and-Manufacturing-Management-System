#!/usr/bin/env python3
"""Item 3 HA & Zero-Downtime Drill:
Demonstrates behind-Nginx dual-replica rolling restarts AND live expand-and-contract
schema migration with backward-compatible optional field writes under continuous HTTP load.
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

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get("ERP_BASE_URL", "http://localhost:8080")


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


def run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def http_json(method: str, path: str, *, token: str | None = None, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
    req_headers = {"Accept": "application/json"}
    if token:
        req_headers["Authorization"] = f"Bearer {token}"
    if headers:
        req_headers.update(headers)
    data = None
    if body is not None:
        req_headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "ignore")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"raw": raw}
        return exc.code, parsed


def wait_service_healthy(service: str, timeout_s: int = 60) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        out = run(["docker", "compose", "ps", "--format", "json", service])
        if '"Health":"healthy"' in out or '"health":"healthy"' in out.lower():
            return
        time.sleep(1.5)
    raise TimeoutError(f"Service {service} did not become healthy within {timeout_s}s")


def main() -> int:
    env = load_env()
    manager_pw = env.get("ERP_DEV_MANAGER_PASSWORD", "").strip()
    if not manager_pw:
        print("Missing ERP_DEV_MANAGER_PASSWORD in .env", file=sys.stderr)
        return 2

    status, login_body = http_json(
        "POST",
        "/api/v1/accounts/auth/login/",
        body={"username": "dev_manager", "password": manager_pw},
    )
    if status != 200:
        raise RuntimeError(f"Login failed: {status} {login_body}")
    token = login_body["access"]

    _, custs = http_json("GET", "/api/v1/sales/customers/?page_size=10", token=token)
    _, whs = http_json("GET", "/api/v1/inventory/warehouses/?page_size=10", token=token)
    _, prods = http_json("GET", "/api/v1/inventory/products/?page_size=20", token=token)

    cust = custs["results"][0]
    wh = next((w for w in whs["results"] if w["code"] == "WH-MAIN"), whs["results"][0])
    # Use WH-BENCH + BENCH-BULK-01 if present so we never starve OAK stock; fall back to OAK-DINING-CHAIR
    prod_bulk = next((p for p in prods["results"] if p["sku"] == "BENCH-BULK-01"), None)
    wh_bench = next((w for w in whs["results"] if w["code"] == "WH-BENCH"), None)
    if prod_bulk and wh_bench:
        write_wh_id, write_prod_id = wh_bench["id"], prod_bulk["id"]
    else:
        write_wh_id = wh["id"]
        write_prod_id = prods["results"][0]["id"]

    stop_flag = threading.Event()
    stats_lock = threading.Lock()
    stats = {"total": 0, "ok_2xx": 0, "failures": [], "legacy_orders_ok": 0, "expedited_orders_ok": 0}

    def read_worker(worker_id: int) -> None:
        paths = [
            "/health",
            "/api/v1/reporting/dashboard/",
            "/api/v1/inventory/stock/?page_size=10",
            "/api/v1/sales/orders/?page_size=10",
        ]
        idx = worker_id
        while not stop_flag.is_set():
            path = paths[idx % len(paths)]
            idx += 1
            try:
                st, _ = http_json("GET", path, token=token)
                with stats_lock:
                    stats["total"] += 1
                    if st == 200:
                        stats["ok_2xx"] += 1
                    else:
                        stats["failures"].append({"kind": "read", "path": path, "status": st})
            except Exception as exc:
                with stats_lock:
                    stats["total"] += 1
                    stats["failures"].append({"kind": "read_exc", "path": path, "err": str(exc)})
            time.sleep(0.15)

    def write_worker() -> None:
        idx = 0
        while not stop_flag.is_set():
            use_expedited = idx % 2 == 1
            idx += 1
            payload = {
                "customer_id": cust["id"],
                "warehouse_id": write_wh_id,
                "auto_reserve": False,
                "notes": f"ha-drill-{idx}",
                "lines": [{"product_id": write_prod_id, "quantity": "1.0000"}],
            }
            if use_expedited:
                payload["priority"] = "expedited"
            try:
                st, body = http_json(
                    "POST",
                    "/api/v1/sales/orders/",
                    token=token,
                    body=payload,
                    headers={"Idempotency-Key": f"ha-{uuid.uuid4()}"},
                )
                with stats_lock:
                    stats["total"] += 1
                    if st == 201:
                        stats["ok_2xx"] += 1
                        if use_expedited and body.get("priority") == "expedited":
                            stats["expedited_orders_ok"] += 1
                        elif not use_expedited and body.get("priority") == "standard":
                            stats["legacy_orders_ok"] += 1
                    else:
                        stats["failures"].append({"kind": "write", "status": st, "body": body})
            except Exception as exc:
                with stats_lock:
                    stats["total"] += 1
                    stats["failures"].append({"kind": "write_exc", "err": str(exc)})
            time.sleep(0.4)

    threads = [threading.Thread(target=read_worker, args=(i,), daemon=True) for i in range(4)]
    threads.append(threading.Thread(target=write_worker, daemon=True))
    for t in threads:
        t.start()

    try:
        time.sleep(2.0)

        # (a) Rolling restart of both backend replicas under live load
        print("[Phase A] Rolling restart: restarting backend while backend-replica serves traffic...")
        t0_rr = time.perf_counter()
        run(["docker", "compose", "restart", "backend"])
        wait_service_healthy("backend")
        print("[Phase A] backend healthy; restarting backend-replica while backend serves traffic...")
        run(["docker", "compose", "restart", "backend-replica"])
        wait_service_healthy("backend-replica")
        rolling_restart_s = round(time.perf_counter() - t0_rr, 2)

        with stats_lock:
            phase_a_snapshot = {
                "total": stats["total"],
                "ok_2xx": stats["ok_2xx"],
                "failures": len(stats["failures"]),
                "rolling_restart_seconds": rolling_restart_s,
            }

        # (b) Expand-and-contract schema migration under live load
        # Step down constraint -> nullable expand stage (0002), inject NULL sample, chunk-backfill & contract (0003)
        print("[Phase B] Stepping to Expand stage (0002: nullable priority) under live load...")
        t0_mig = time.perf_counter()
        run(["docker", "compose", "exec", "-T", "backend", "python", "manage.py", "migrate", "sales", "0002"])
        run(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                "db",
                "sh",
                "-lc",
                'psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" '
                '-c "UPDATE sales_salesorder SET priority = NULL WHERE id IN (SELECT id FROM sales_salesorder LIMIT 500);"',
            ]
        )
        time.sleep(2.0)
        print("[Phase B] Executing batched backfill + Contract migration (0003: NOT NULL + CHECK) under live load...")
        run(["docker", "compose", "exec", "-T", "backend", "python", "manage.py", "migrate", "sales", "0003"])
        migration_s = round(time.perf_counter() - t0_mig, 2)
        time.sleep(1.5)
    finally:
        stop_flag.set()
        for t in threads:
            t.join(timeout=5)

    report = {
        "phase_a_rolling_restart": phase_a_snapshot,
        "phase_b_expand_contract_seconds": migration_s,
        "overall_total_requests": stats["total"],
        "overall_2xx_requests": stats["ok_2xx"],
        "legacy_clients_omitting_priority_201": stats["legacy_orders_ok"],
        "new_clients_expedited_priority_201": stats["expedited_orders_ok"],
        "failed_requests_count": len(stats["failures"]),
        "failures_sample": stats["failures"][:5],
    }
    print(json.dumps(report, indent=2))
    return 0 if len(stats["failures"]) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
