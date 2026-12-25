#!/usr/bin/env python3
"""Repeatable Item 2 load-test runner: seeds 10k/150k volume, runs k6 in Docker, verifies invariants."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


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


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(cmd)}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def check_invariants() -> dict[str, object]:
    py_script = """
import json
from decimal import Decimal
from apps.inventory.models import StockBalance
from apps.finance.selectors import get_trial_balance, get_inventory_valuation_report
from apps.sales.models import SalesOrder
from apps.inventory.models import InventoryTransaction
from apps.finance.models import JournalLine

neg_on_hand = StockBalance.objects.filter(quantity_on_hand__lt=Decimal("0")).count()
neg_reserved = StockBalance.objects.filter(quantity_reserved__lt=Decimal("0")).count()
over_reserved = StockBalance.objects.filter(quantity_reserved__gt=StockBalance.objects.values("quantity_on_hand")[:1]).count() if False else 0
bad_avail = sum(1 for b in StockBalance.objects.all() if b.quantity_reserved > b.quantity_on_hand)
contend = StockBalance.objects.filter(product__sku="BENCH-CONTENTION", warehouse__code="WH-BENCH").first()
tb = get_trial_balance(company_code="DEFAULT")
val = get_inventory_valuation_report(company_code="DEFAULT")
print(json.dumps({
    "sales_orders_count": SalesOrder.objects.count(),
    "inventory_transactions_count": InventoryTransaction.objects.count(),
    "journal_lines_count": JournalLine.objects.count(),
    "negative_on_hand_rows": neg_on_hand,
    "negative_reserved_rows": neg_reserved,
    "oversold_rows": bad_avail,
    "contention_on_hand": str(contend.quantity_on_hand) if contend else None,
    "contention_reserved": str(contend.quantity_reserved) if contend else None,
    "contention_available": str(contend.quantity_available) if contend else None,
    "trial_balance_is_balanced": bool(tb["is_balanced"]),
    "trial_balance_debit": str(tb["grand_total_debit"]),
    "trial_balance_credit": str(tb["grand_total_credit"]),
    "inventory_is_reconciled": bool(val["is_reconciled"]),
    "inventory_variance": str(val["variance"]),
}))
"""
    res = run(["docker", "compose", "exec", "-T", "backend", "python", "manage.py", "shell", "-c", py_script])
    return json.loads(res.stdout.strip().splitlines()[-1])


def main() -> int:
    env = load_env()
    bench_pass = (env.get("ERP_BENCH_PASSWORD") or env.get("ERP_DEV_MANAGER_PASSWORD") or "").strip()
    if not bench_pass:
        print("Missing ERP_DEV_MANAGER_PASSWORD or ERP_BENCH_PASSWORD in .env", file=sys.stderr)
        return 2

    print("Seeding high-volume benchmark dataset (10,000 sales orders, 150,000+ ledger rows)...")
    seed_res = run(
        ["docker", "compose", "exec", "-T", "backend", "python", "manage.py", "seed_benchmark_data"]
    )
    print(seed_res.stdout.strip())

    # Discover compose bridge network automatically
    net_res = run(
        [
            "docker",
            "compose",
            "ps",
            "--format",
            "{{.Name}}",
        ]
    )
    container_name = net_res.stdout.strip().splitlines()[0]
    inspect_net = run(
        [
            "docker",
            "inspect",
            "-f",
            "{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}",
            container_name,
        ]
    )
    network_name = inspect_net.stdout.strip()

    k6_script = (ROOT / "infra" / "k6" / "erp_load_test.js").resolve()
    print(f"Running k6 in Docker on network '{network_name}' against http://frontend:8080 (Host: localhost) ...")
    k6_res = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network",
            network_name,
            "-e",
            "ERP_BASE_URL=http://frontend:8080",
            "-e",
            "ERP_HOST_HEADER=localhost",
            "-e",
            f"ERP_BENCH_PASSWORD={bench_pass}",
            "-e",
            "BENCH_USER_COUNT=20",
            "grafana/k6:0.55.0",
            "run",
            "--summary-trend-stats",
            "avg,min,med,max,p(90),p(95),p(99)",
            "-",
        ],
        cwd=str(ROOT),
        input=k6_script.read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        check=False,
    )
    print(k6_res.stdout)
    if k6_res.stderr:
        print(k6_res.stderr, file=sys.stderr)

    invariants = check_invariants()
    print("=== POST-LOAD INVARIANTS ===")
    print(json.dumps(invariants, indent=2))

    if (
        invariants["negative_on_hand_rows"] != 0
        or invariants["negative_reserved_rows"] != 0
        or invariants["oversold_rows"] != 0
        or not invariants["trial_balance_is_balanced"]
        or not invariants["inventory_is_reconciled"]
    ):
        print("POST-LOAD INVARIANT FAILURE!", file=sys.stderr)
        return 1

    return k6_res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
