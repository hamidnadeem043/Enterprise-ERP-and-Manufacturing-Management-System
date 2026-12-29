# ADR-0017: Benchmark Tail Latency, Row-Lock Convoying, and Gunicorn Worker Concurrency Trade-Off

- **Status:** Accepted
- **Date:** 2026-12-29
- **Context:** Phase 9 benchmarking evaluated two workload shapes against the `150,000+`-row benchmark dataset on Docker (`PostgreSQL 16.6`, `2 × Gunicorn` backend replicas behind `Nginx`):
  1. An **unthrottled `20`-VU concurrent lock-burst** scenario (`per-vu-iterations` against a single `BENCH-CONTENTION` SKU row).
  2. A **steady `5`-minute mixed workload** (`30 req/s` target: `1/s` Argon2 login, `10/s` dashboard reads, `14/s` stock reads, `5/s` stock-contention orders), repeated **`3` times** with medians reported.

## Observations (Before vs. After & Controlled Isolation)

1. **Multi-threaded (`3 workers × 4 gthread` threads):** Under CPython GIL contention (`Argon2` password verification + JSON serialization), `order_contention p99` regressed sharply to `841.09 ms` under `20`-VU bursts. Multi-threading is **rejected** for this synchronous CPU+DB workload.
2. **Worker Count (`3 -> 6` sync workers/replica) + Persistent Connections (`CONN_MAX_AGE=60`):**
   - Holding `0004` indexes off vs. on while keeping `6` workers and `CONN_MAX_AGE=60` constant proved that **nearly all steady `5m` (`30 req/s` target) HTTP latency gains** came from `6` workers + `CONN_MAX_AGE=60` (`dashboard p50`: `68.91 -> 28.76 ms`, `stock_reads p50`: `32.19 -> 9.63 ms`), not from the indexes alone (`dashboard p50`: `28.76` without `0004` vs. `29.61 ms` with `0004`).
   - On a single-company ledger where `~100%` of `JournalEntry` rows are `'DEFAULT' / 'posted'`, PostgreSQL correctly keeps `Parallel Seq Scan` even with `finance.0004` present (`42.36 ms` vs. `46.21 ms` `EXPLAIN ANALYZE`).
3. **Hot-Row Burst Regression (`20`-VU All-At-Once Contention):**
   - Under simultaneous `20`-VU bursts against one `BENCH-CONTENTION` SKU row, doubling Gunicorn processes (`6 -> 12` total) **worsened `order_contention` tail latency (`p95`: `378.41 -> 441.47 ms`, `p99`: `414.48 -> 508.28 ms`) and `login` (`p95`: `317.89 -> 377.48 ms`, `p99`: `405.39 -> 443.52 ms`)**.
   - Note that `30 req/s` is the paced k6 arrival target (`constant-arrival-rate`), **not** a measured saturation ceiling.

## Why Tail Latency Increases with More Workers Under Hot-Row Lock Contention

1. **Lock Convoying (`SELECT ... FOR UPDATE`):** All `20` VUs serialize on the exact same `StockBalance` row in PostgreSQL. With `6` total workers (`3/replica`), the extra requests wait outside PostgreSQL in Gunicorn's socket backlog while `6` transactions commit quickly. Doubling to `12` total workers admits twice as many concurrent transactions into PostgreSQL simultaneously, lengthening row-lock wait chains and increasing context switching on a single Docker host VM.
2. **CPU Contention Against Argon2id Logins:** Argon2id intentionally consumes CPU + RAM per login (~95–130 ms). When `12` workers execute heavyweight serialization and transaction retries concurrently on shared host cores, simultaneous Argon2 logins experience CPU run-queue jitter, stretching login `p95`/`p99`.
3. **PostgreSQL Connection Count Budget:** `N_replicas × N_workers` directly opens persistent connections (`CONN_MAX_AGE=60`). Beyond a modest worker count, extra connections increase PostgreSQL buffer/lock contention without adding parallel throughput on serialized hot SKUs.

## Decision & Trade-Offs

- **Retain sync multi-process Gunicorn workers (`--workers 6` for steady `<= 30–50 req/s` mixed workloads, tunable via `BENCH_GUNICORN_WORKERS`), keep `CONN_MAX_AGE=60` with `CONN_HEALTH_CHECKS=True`, and keep the composite covering indexes (`finance.0004`, `inventory.0004`).**
- **Explicit Trade-Off Accepted:**
  - Read latency (`p95 = 18.99 ms` stock, `63.27 ms` dashboard) stays well inside the `< 300 ms` target under steady `30 req/s` load, and correctness under contention remains `100%` (`0` oversells, `0` negative rows, `0` DB deadlocks).
  - If burst contention on hot SKUs exceeds single-row serialization limits in future production growth, the mitigation path is **not** raising Gunicorn workers endlessly, but: (a) introducing PgBouncer transaction pooling, (b) sizing workers strictly to `(2 × CPU cores) + 1`, and (c) moving Argon2 logins or non-transactional read caching onto dedicated worker pools / read replicas.
