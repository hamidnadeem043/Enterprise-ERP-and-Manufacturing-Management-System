# Service Level Objectives (SLOs) & Error Budgets

## 1. Defined Measurable SLOs

| SLO | Indicator (SLI) | Objective | Rolling Window | Error Budget | Alert Rule |
|---|---|---|---|---|---|
| **SLO-1: Availability** | Non-5xx responses / total HTTP responses (`django_http_responses_total_by_status_total`) + Prometheus `up{job="erp-backend"}` | `>= 99.9%` | 30 days | `0.1%` (~43m 12s downtime equivalent or 1,000 5xx per 1M requests) | `ErpBackendInstanceDown`, `ErpHigh5xxErrorRate`, `ErpDatabaseErrorsDetected` |
| **SLO-2: Latency** | HTTP p95 duration (`django_http_requests_latency_including_middlewares_seconds_bucket`) & locked inventory op p95 (`erp_stock_operation_duration_seconds_bucket`) | API `p95 <= 250ms` (standard reads/writes); Stock ops `p95 <= 150ms` | 30 days (5m alert eval) | `<= 5%` of requests slower than target | `ErpHighApiLatencyP95`, `ErpStockOperationSlowP95` |
| **SLO-3: Correctness** | `erp_negative_stock_balances == 0` AND `erp_unbalanced_posted_journals == 0` | `100%` (zero violations allowed) | Continuous (every scrape) | **Zero budget (`0`):** any breach triggers immediate P1 incident & freeze | `ErpNegativeStockViolation`, `ErpUnbalancedLedgerViolation` |

## 2. Error Budget Policy

- **> 50% monthly error budget remaining:** Normal feature releases and expand-and-contract migrations proceed with CI gates.
- **20%–50% error budget remaining (or fast-burn `ErpHigh5xxErrorRate` > 1% for 2m):** Freeze non-essential API changes; prioritize latency/pool tuning and chaos tests.
- **Budget exhausted or any SLO-3 Correctness breach:** Halt deployments immediately, run root-cause analysis (`X-Trace-Id` log correlation + PostgreSQL ledger/audit verification), and verify invariants via `scripts/backup_restore_drill.py` before resuming releases.

## 3. End-to-End Trace ID Correlation

1. Every incoming HTTP request is assigned (or validated for `[A-Za-z0-9\-_]{8,64}`) a request `X-Trace-Id` in `config.middleware.TraceIdMiddleware`.
2. That trace ID is stored in a `contextvars.ContextVar` read by `config.logging.StructuredJsonFormatter`, injected into every backend JSON log line (`trace_id`), returned on every HTTP response header (`X-Trace-Id`), embedded in every JSON error envelope (`error.trace_id`), and recorded inside `audit_auditlog.trace_id` for state-changing business actions.
3. The React SPA displays `traceId` in `TraceErrorBanner` so operators can grep container logs (`docker compose logs backend | Select-String <trace_id>`) cleanly without stack traces or internal SQL leakage.
