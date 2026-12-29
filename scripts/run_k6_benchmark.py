#!/usr/bin/env python3
"""Repeatable Item 1/2 load-test runner against the isolated benchmark Compose stack.

Seeds 10,000+ sales orders, 150,000+ ledger rows, 30 bench users, and a 1,200-unit
contention SKU pool on `erp-bench` (`docker-compose.bench.yml`), runs k6 for a steady
5-minute 30 req/s mixed workload N times (default 3), computes exact per-metric medians
plus before/after tables, and verifies financial + stock invariants after every run.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import statistics
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
COMPOSE_BASE = [
    "docker",
    "compose",
    "-p",
    "erp-bench",
    "-f",
    "docker-compose.bench.yml",
]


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
            f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def check_invariants() -> dict[str, object]:
    py_script = """
import json
from decimal import Decimal
from apps.inventory.models import StockBalance, InventoryTransaction
from apps.finance.selectors import get_trial_balance, get_inventory_valuation_report
from apps.sales.models import SalesOrder
from apps.finance.models import JournalLine

neg_on_hand = StockBalance.objects.filter(quantity_on_hand__lt=Decimal("0")).count()
neg_reserved = StockBalance.objects.filter(quantity_reserved__lt=Decimal("0")).count()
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
    res = run(
        COMPOSE_BASE
        + ["exec", "-T", "backend", "python", "manage.py", "shell", "-c", py_script]
    )
    return json.loads(res.stdout.strip().splitlines()[-1])


def extract_k6_json(stdout_text: str) -> dict[str, object]:
    marker = "=== K6_SUMMARY_JSON ==="
    idx = stdout_text.find(marker)
    if idx == -1:
        raise ValueError("Missing K6_SUMMARY_JSON marker in k6 output.")
    tail = stdout_text[idx + len(marker) :].strip()
    end_idx = tail.rfind("}")
    return json.loads(tail[: end_idx + 1])


def compute_median_summary(runs: list[dict[str, object]]) -> dict[str, object]:
    def med(values: list[float]) -> float:
        return round(float(statistics.median(values)), 2)

    scenarios = {}
    for s_name in ("login", "dashboard", "stock_reads", "order_contention"):
        scenarios[s_name] = {
            metric: med([float(r["scenarios"][s_name][metric]) for r in runs])
            for metric in ("count", "p50_ms", "p95_ms", "p99_ms", "avg_ms", "max_ms")
        }
    return {
        "run_count": len(runs),
        "duration_seconds": med([float(r["duration_seconds"]) for r in runs]),
        "total_http_requests": med([float(r["total_http_requests"]) for r in runs]),
        "overall_rps": med([float(r["overall_rps"]) for r in runs]),
        "unexpected_http_error_rate": med(
            [float(r["unexpected_http_error_rate"]) for r in runs]
        ),
        "scenarios": scenarios,
        "contention_outcomes": {
            key: med([float(r["contention_outcomes"][key]) for r in runs])
            for key in (
                "reserved_orders",
                "rejected_insufficient_stock",
                "unexpected_failures",
            )
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run isolated k6 ERP benchmark.")
    parser.add_argument("--runs", type=int, default=3, help="Number of k6 runs (default: 3)")
    parser.add_argument("--duration", default="5m", help="k6 scenario duration (default: 5m)")
    parser.add_argument("--user-count", type=int, default=30, help="Benchmark user pool size")
    parser.add_argument("--contention-qty", type=int, default=1200, help="Contention SKU qty per run")
    parser.add_argument("--output-json", default="", help="Optional path to save detailed JSON results")
    args = parser.parse_args()

    env = load_env()
    bench_pass = (env.get("ERP_BENCH_PASSWORD") or env.get("ERP_DEV_MANAGER_PASSWORD") or "").strip()
    if not bench_pass:
        print("Missing ERP_DEV_MANAGER_PASSWORD or ERP_BENCH_PASSWORD in .env", file=sys.stderr)
        return 2

    ps_res = run(COMPOSE_BASE + ["ps", "-q", "frontend"])
    container_id = ps_res.stdout.strip().splitlines()[0]
    inspect_net = run(
        [
            "docker",
            "inspect",
            "-f",
            "{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}",
            container_id,
        ]
    )
    network_name = inspect_net.stdout.strip()
    k6_dir = (ROOT / "infra" / "k6").resolve()
    run_summaries: list[dict[str, object]] = []
    final_invariants: dict[str, object] = {}

    for run_idx in range(1, args.runs + 1):
        print(
            f"\n[Run {run_idx}/{args.runs}] Ensuring benchmark seed "
            f"(10k orders, 150k+ ledger rows, {args.user_count} users, {args.contention_qty} contention qty)..."
        )
        seed_res = run(
            COMPOSE_BASE
            + [
                "exec",
                "-T",
                "backend",
                "python",
                "manage.py",
                "seed_benchmark_data",
                "--bench-users",
                str(args.user_count),
                "--contention-qty",
                str(args.contention_qty),
            ]
        )
        print(seed_res.stdout.strip())

        print(
            f"[Run {run_idx}/{args.runs}] Running k6 ({args.duration} @ 30 req/s target) on network '{network_name}'..."
        )
        k6_res = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                network_name,
                "-v",
                f"{k6_dir}:/scripts:ro",
                "-e",
                "ERP_BASE_URL=http://frontend:8080",
                "-e",
                "ERP_HOST_HEADER=localhost",
                "-e",
                f"ERP_BENCH_PASSWORD={bench_pass}",
                "-e",
                f"BENCH_USER_COUNT={args.user_count}",
                "-e",
                f"BENCH_DURATION={args.duration}",
                "grafana/k6:0.55.0",
                "run",
                "--summary-trend-stats",
                "avg,min,med,max,p(90),p(95),p(99)",
                "/scripts/erp_load_test.js",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        print(k6_res.stdout)
        if k6_res.stderr:
            print(k6_res.stderr, file=sys.stderr)
        if k6_res.returncode != 0:
            return k6_res.returncode

        summary = extract_k6_json(k6_res.stdout)
        run_summaries.append(summary)

        final_invariants = check_invariants()
        print(f"=== POST-RUN {run_idx} INVARIANTS ===")
        print(json.dumps(final_invariants, indent=2))
        if (
            final_invariants["negative_on_hand_rows"] != 0
            or final_invariants["negative_reserved_rows"] != 0
            or final_invariants["oversold_rows"] != 0
            or not final_invariants["trial_balance_is_balanced"]
            or not final_invariants["inventory_is_reconciled"]
        ):
            print("POST-LOAD INVARIANT FAILURE!", file=sys.stderr)
            return 1

    median_summary = compute_median_summary(run_summaries)
    print("\n=== MEDIAN SUMMARY ACROSS RUNS ===")
    print(json.dumps(median_summary, indent=2))

    if args.output_json:
        out_path = ROOT / args.output_json
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "runs": run_summaries,
                    "median": median_summary,
                    "final_invariants": final_invariants,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"Saved detailed benchmark JSON to {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
