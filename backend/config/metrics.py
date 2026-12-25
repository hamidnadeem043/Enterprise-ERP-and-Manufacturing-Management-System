"""Custom Prometheus domain metrics for stock-operation timing and correctness gauges."""
from contextlib import contextmanager
import time

from django.db import DatabaseError
from prometheus_client import Counter, Gauge, Histogram

STOCK_OPERATION_DURATION = Histogram(
    "erp_stock_operation_duration_seconds",
    "Wall-clock latency of locked transactional inventory ledger operations.",
    labelnames=("operation",),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)

STOCK_OPERATIONS_TOTAL = Counter(
    "erp_stock_operations_total",
    "Total count of transactional inventory ledger operations by operation and outcome.",
    labelnames=("operation", "outcome"),
)

NEGATIVE_STOCK_GAUGE = Gauge(
    "erp_negative_stock_balances",
    "Current count of StockBalance rows with negative on-hand, reserved, or available quantity.",
)

UNBALANCED_JOURNALS_GAUGE = Gauge(
    "erp_unbalanced_posted_journals",
    "Current count of posted JournalEntry rows whose debits do not equal credits.",
)


@contextmanager
def observe_stock_operation(operation: str):
    """Record execution duration and success/failure outcome for an inventory operation."""
    op_label = str(operation)
    start = time.perf_counter()
    outcome = "success"
    try:
        yield
    except Exception as exc:
        outcome = getattr(exc, "default_code", type(exc).__name__.lower())
        raise
    finally:
        elapsed = time.perf_counter() - start
        STOCK_OPERATION_DURATION.labels(operation=op_label).observe(elapsed)
        STOCK_OPERATIONS_TOTAL.labels(operation=op_label, outcome=outcome).inc()


def update_correctness_gauges() -> None:
    """Refresh financial/inventory correctness gauges when a live database connection exists."""
    try:
        from django.db import connection
        from django.db.models import F, Q

        if not connection.settings_dict.get("NAME"):
            return
        from apps.inventory.models import StockBalance

        bad_stock = StockBalance.objects.filter(
            Q(quantity_on_hand__lt=0)
            | Q(quantity_reserved__lt=0)
            | Q(quantity_on_hand__lt=F("quantity_reserved"))
        ).count()
        NEGATIVE_STOCK_GAUGE.set(bad_stock)

        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT je.id
                    FROM finance_journalentry je
                    LEFT JOIN finance_journalline jl ON jl.entry_id = je.id
                    WHERE je.status = 'posted'
                    GROUP BY je.id
                    HAVING COUNT(jl.id) < 2
                        OR COALESCE(SUM(jl.debit), 0) <> COALESCE(SUM(jl.credit), 0)
                ) bad;
                """
            )
            bad_journals = int(cur.fetchone()[0])
        UNBALANCED_JOURNALS_GAUGE.set(bad_journals)
    except (DatabaseError, Exception):
        # Unit tests running without DB access skip gauge refresh cleanly.
        return
