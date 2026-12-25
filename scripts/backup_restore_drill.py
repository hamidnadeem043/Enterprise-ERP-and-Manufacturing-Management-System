#!/usr/bin/env python3
"""Automated PostgreSQL custom-format backup and restore verification drill.

Creates a `pg_dump -Fc` snapshot in `backups/`, restores into a fresh database
(`erp_restore_drill`), verifies row-count parity, constraint/trigger parity,
active trigger blocking on ledger/audit tables, and Django finance/inventory
invariants inside the restored database, then reports real RTO/RPO metrics.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKUPS_DIR = ROOT / "backups"

CORE_TABLES = [
    "accounts_user",
    "audit_auditlog",
    "inventory_warehouse",
    "inventory_product",
    "inventory_stockbalance",
    "inventory_inventorytransaction",
    "sales_customer",
    "sales_salesorder",
    "procurement_supplier",
    "procurement_purchaseorder",
    "manufacturing_billofmaterials",
    "manufacturing_workorder",
    "finance_account",
    "finance_journalentry",
    "finance_journalline",
    "finance_invoice",
    "finance_customerpayment",
]

REQUIRED_TRIGGERS = [
    "audit_auditlog_immutable",
    "inventory_ledger_immutable",
    "finance_journalentry_balanced",
    "finance_journalentry_immutable",
    "finance_journalline_balanced",
    "finance_journalline_immutable",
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


def run(cmd: list[str], *, input_bytes: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        input=input_bytes,
        capture_output=True,
        check=False,
    )
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "ignore").strip()
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\nstderr: {err}")
    return proc


def db_psql(db_name: str, sql: str, *, raise_on_error: bool = True) -> subprocess.CompletedProcess:
    return run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "db",
            "sh",
            "-lc",
            f'psql -v ON_ERROR_STOP=1 -At -F "|" --username "$POSTGRES_USER" --dbname "{db_name}"',
        ],
        input_bytes=sql.encode("utf-8"),
        check=raise_on_error,
    )


def collect_table_counts(db_name: str) -> dict[str, int]:
    queries = [f"SELECT '{tbl}', COUNT(*) FROM {tbl}" for tbl in CORE_TABLES]
    sql = " UNION ALL ".join(queries) + ";"
    res = db_psql(db_name, sql)
    counts: dict[str, int] = {}
    for line in res.stdout.decode("utf-8").splitlines():
        if "|" in line:
            tbl, cnt = line.split("|", 1)
            counts[tbl.strip()] = int(cnt.strip())
    return counts


def collect_constraints_and_triggers(db_name: str) -> tuple[dict[str, int], dict[str, str]]:
    con_res = db_psql(
        db_name,
        """
        SELECT c.contype::text, COUNT(*)
        FROM pg_constraint c
        JOIN pg_namespace n ON n.oid = c.connamespace
        WHERE n.nspname = 'public'
        GROUP BY c.contype
        ORDER BY c.contype;
        """,
    )
    constraints: dict[str, int] = {}
    for line in con_res.stdout.decode("utf-8").splitlines():
        if "|" in line:
            k, v = line.split("|", 1)
            constraints[k.strip()] = int(v.strip())

    trig_res = db_psql(
        db_name,
        """
        SELECT t.tgname, t.tgenabled::text
        FROM pg_trigger t
        JOIN pg_class tbl ON tbl.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = tbl.relnamespace
        WHERE n.nspname = 'public' AND NOT t.tgisinternal
        ORDER BY t.tgname;
        """,
    )
    triggers: dict[str, str] = {}
    for line in trig_res.stdout.decode("utf-8").splitlines():
        if "|" in line:
            k, v = line.split("|", 1)
            triggers[k.strip()] = v.strip()
    return constraints, triggers


def verify_active_triggers(db_name: str) -> list[str]:
    checks: list[tuple[str, str]] = [
        (
            "audit_update_blocked",
            "DO $$ DECLARE tid uuid; BEGIN SELECT id INTO tid FROM audit_auditlog LIMIT 1; IF tid IS NOT NULL THEN UPDATE audit_auditlog SET action='tampered' WHERE id=tid; ELSE RAISE EXCEPTION 'audit_empty'; END IF; END $$;",
        ),
        (
            "audit_delete_blocked",
            "DO $$ DECLARE tid uuid; BEGIN SELECT id INTO tid FROM audit_auditlog LIMIT 1; IF tid IS NOT NULL THEN DELETE FROM audit_auditlog WHERE id=tid; ELSE RAISE EXCEPTION 'audit_empty'; END IF; END $$;",
        ),
        (
            "inventory_ledger_update_blocked",
            "DO $$ DECLARE tid uuid; BEGIN SELECT id INTO tid FROM inventory_inventorytransaction LIMIT 1; IF tid IS NOT NULL THEN UPDATE inventory_inventorytransaction SET reference='tampered' WHERE id=tid; ELSE RAISE EXCEPTION 'inv_empty'; END IF; END $$;",
        ),
        (
            "finance_journal_update_blocked",
            "DO $$ DECLARE tid uuid; BEGIN SELECT id INTO tid FROM finance_journalentry WHERE status='posted' LIMIT 1; IF tid IS NOT NULL THEN UPDATE finance_journalentry SET description='tampered' WHERE id=tid; ELSE RAISE EXCEPTION 'je_empty'; END IF; END $$;",
        ),
        (
            "finance_unbalanced_journal_blocked",
            """
            BEGIN;
            SET CONSTRAINTS finance_journalentry_balanced IMMEDIATE;
            DO $$
            DECLARE pid uuid;
            BEGIN
                SELECT id INTO pid FROM finance_accountingperiod LIMIT 1;
                INSERT INTO finance_journalentry (
                    id, company_code, entry_number, entry_date, period_id, status,
                    is_manual, source_type, source_id, event, description, currency, created_at
                ) VALUES (
                    '00000000-0000-0000-0000-000000009999', 'DEFAULT', 'JE-BAD-DRILL',
                    CURRENT_DATE, pid, 'posted', true, '', '', '', 'Unbalanced probe', 'USD', NOW()
                );
            END $$;
            COMMIT;
            """,
        ),
    ]
    blocked: list[str] = []
    for name, sql in checks:
        res = db_psql(db_name, sql, raise_on_error=False)
        if res.returncode == 0:
            raise RuntimeError(f"Trigger check FAILED to block illegal mutation: {name}")
        stderr = res.stderr.decode("utf-8", "ignore").strip().splitlines()[-1]
        if "_empty" in stderr or "does not exist" in stderr or "docker" in stderr.lower():
            raise RuntimeError(f"Unexpected error during trigger check {name}: {stderr}")
        blocked.append(f"{name} -> BLOCKED ({stderr})")
    return blocked


def verify_django_invariants(db_name: str) -> dict[str, object]:
    py_script = """
import json
from decimal import Decimal
from apps.inventory.models import StockBalance
from apps.finance.selectors import get_trial_balance, get_inventory_valuation_report

neg_on_hand = StockBalance.objects.filter(quantity_on_hand__lt=Decimal("0")).count()
neg_reserved = StockBalance.objects.filter(quantity_reserved__lt=Decimal("0")).count()
tb = get_trial_balance(company_code="DEFAULT")
val = get_inventory_valuation_report(company_code="DEFAULT")
payload = {
    "negative_on_hand_rows": neg_on_hand,
    "negative_reserved_rows": neg_reserved,
    "trial_balance_is_balanced": bool(tb["is_balanced"]),
    "trial_balance_debit": str(tb["grand_total_debit"]),
    "trial_balance_credit": str(tb["grand_total_credit"]),
    "inventory_subledger_value": str(val["subledger_total_value"]),
    "inventory_gl_balance": str(val["gl_total_inventory_balance"]),
    "inventory_variance": str(val["variance"]),
    "inventory_is_reconciled": bool(val["is_reconciled"]),
}
print(json.dumps(payload))
"""
    res = run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "-e",
            f"POSTGRES_DB={db_name}",
            "backend",
            "python",
            "manage.py",
            "shell",
            "-c",
            py_script,
        ]
    )
    out_line = res.stdout.decode("utf-8").strip().splitlines()[-1]
    data = json.loads(out_line)
    if data["negative_on_hand_rows"] != 0 or data["negative_reserved_rows"] != 0:
        raise RuntimeError(f"Negative stock found in restored DB: {data}")
    if not data["trial_balance_is_balanced"]:
        raise RuntimeError(f"Trial balance unbalanced in restored DB: {data}")
    if not data["inventory_is_reconciled"]:
        raise RuntimeError(f"Inventory sub-ledger != GL in restored DB: {data}")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="PostgreSQL backup and restore drill.")
    parser.add_argument("--keep-db", action="store_true", help="Keep erp_restore_drill DB after drill.")
    parser.add_argument(
        "--target-db",
        default="erp_restore_drill",
        help="Throwaway PostgreSQL database name for restore verification.",
    )
    args = parser.parse_args()

    env = load_env()
    source_db = env.get("POSTGRES_DB", "erp_db")
    target_db = args.target_db
    if target_db == source_db:
        print("Refusing to restore over primary database.", file=sys.stderr)
        return 2

    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump_path = BACKUPS_DIR / f"erp_backup_{ts}.dump"

    t0_backup = time.perf_counter()
    dump_proc = run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "db",
            "sh",
            "-lc",
            f'pg_dump -Fc -Z 6 --username "$POSTGRES_USER" "{source_db}"',
        ]
    )
    dump_path.write_bytes(dump_proc.stdout)
    backup_duration_s = round(time.perf_counter() - t0_backup, 3)
    dump_size_bytes = dump_path.stat().st_size

    source_counts = collect_table_counts(source_db)
    source_constraints, source_triggers = collect_constraints_and_triggers(source_db)

    t0_restore = time.perf_counter()
    # Drop & recreate fresh target DB cleanly, grant app role rights, and pg_restore custom dump.
    run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "db",
            "sh",
            "-lc",
            (
                f'psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres '
                f'-c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = \'{target_db}\';" '
                f'-c "DROP DATABASE IF EXISTS {target_db};" '
                f'-c "CREATE DATABASE {target_db};"'
            ),
        ]
    )
    run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "db",
            "sh",
            "-lc",
            f'pg_restore -Fc --no-owner --single-transaction --username "$POSTGRES_USER" --dbname "{target_db}"',
        ],
        input_bytes=dump_path.read_bytes(),
    )
    run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "db",
            "sh",
            "-lc",
            (
                f'psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "{target_db}" '
                f'-c "GRANT CONNECT ON DATABASE {target_db} TO \\"${{POSTGRES_APP_USER}}\\";" '
                f'-c "GRANT USAGE, CREATE ON SCHEMA public TO \\"${{POSTGRES_APP_USER}}\\";" '
                f'-c "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO \\"${{POSTGRES_APP_USER}}\\";" '
                f'-c "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO \\"${{POSTGRES_APP_USER}}\\";"'
            ),
        ]
    )
    restore_duration_s = round(time.perf_counter() - t0_restore, 3)

    t0_verify = time.perf_counter()
    restored_counts = collect_table_counts(target_db)
    if restored_counts != source_counts:
        raise RuntimeError(f"Row count mismatch!\nSource: {source_counts}\nRestored: {restored_counts}")

    restored_constraints, restored_triggers = collect_constraints_and_triggers(target_db)
    if restored_constraints != source_constraints:
        raise RuntimeError(
            f"Constraint count mismatch! Source={source_constraints} Restored={restored_constraints}"
        )
    missing_triggers = [t for t in REQUIRED_TRIGGERS if restored_triggers.get(t) != "O"]
    if missing_triggers or restored_triggers != source_triggers:
        raise RuntimeError(
            f"Trigger parity failure! missing={missing_triggers}, source={source_triggers}, restored={restored_triggers}"
        )

    blocked_mutations = verify_active_triggers(target_db)
    invariants = verify_django_invariants(target_db)
    verify_duration_s = round(time.perf_counter() - t0_verify, 3)

    if not args.keep_db:
        run(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                "db",
                "sh",
                "-lc",
                (
                    f'psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres '
                    f'-c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = \'{target_db}\';" '
                    f'-c "DROP DATABASE IF EXISTS {target_db};"'
                ),
            ]
        )

    report = {
        "timestamp_utc": ts,
        "backup_file": str(dump_path.relative_to(ROOT)).replace("\\", "/"),
        "dump_size_bytes": dump_size_bytes,
        "backup_duration_seconds": backup_duration_s,
        "restore_duration_seconds": restore_duration_s,
        "verify_duration_seconds": verify_duration_s,
        "total_rto_measured_seconds": round(restore_duration_s + verify_duration_s, 3),
        "rpo_schedule": "15 minutes (cron pg_dump -Fc; <=15m RPO, or ~0-5s future WAL/PITR)",
        "row_count_parity": "EXACT MATCH across all 17 core tables",
        "table_counts": restored_counts,
        "constraints_by_type": restored_constraints,
        "required_triggers_enabled": REQUIRED_TRIGGERS,
        "trigger_block_proofs": blocked_mutations,
        "django_invariants": invariants,
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
