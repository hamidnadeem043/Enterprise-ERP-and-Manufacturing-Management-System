# Performance, Scalability, and Resilience Report

All measurements below were captured directly against the isolated benchmark Docker Compose stack (`erp-bench` / `docker-compose.bench.yml`, PostgreSQL 16.6 Alpine, dual `Gunicorn` + `Django 5.2` replicas behind `Nginx`, `k6 v0.55.0`). No synthetic extrapolation or smoothed numbers are used.

---

## 1. Numeric Performance Targets & Benchmark Dataset

- **Explicit Steady-State SLA Targets (`5`-Minute Mixed Workload):**
  - **Sustained Mixed Throughput:** `>= 29.5 req/s` (`30 req/s` nominal arrival target: `60/min` login + `10/s` dashboard + `14/s` stock reads + `5/s` stock-contention orders -> `~9,036` requests per `5m` run, providing `>= 300` logins and `>= 1,500`–`4,200` API requests per scenario so `p99` is statistically meaningful).
  - **Read Tail Latency:** `p95 < 300 ms` for reads (`dashboard_reads` and `stock_reads`).
  - **Error & Correctness Bounds:** `0` unexpected `5xx`/`429` errors; `0` negative/oversold stock; `SUM(debit) == SUM(credit)`; inventory sub-ledger variance = `$0.00`.
- **Dataset (`manage.py seed_benchmark_data`):**
  - `10,000` -> `12,400` `SalesOrder` rows across runs
  - `50,007` -> `52,410` append-only `InventoryTransaction` ledger rows
  - `100,034` -> `100,040` double-entry `JournalLine` rows (`150,041` -> `152,450` total ledger rows)
  - Contention SKU `BENCH-CONTENTION` at `WH-BENCH` topped up to `1,200.0000` available units before each `5m` run (`2` units/order = `600` exact `201 Created` reservations + `~901` deterministic `409 insufficient_stock` rejections).

---

## 2. Steady 5-Minute Workload Results (`3×` Runs, Median Reported)

### Before (`3` Workers/Replica, `CONN_MAX_AGE=0`, Pre-Index `0003`) vs. After (`6` Workers/Replica, `CONN_MAX_AGE=60`, Covering Indexes `0004`)

| Scenario (Requests / Run) | Config | p50 (ms) | p95 (ms) | p99 (ms) | Avg (ms) | Max (ms) | Target Met? |
|---|---|---|---|---|---|---|---|
| **Login** (`301` reqs) | **Before (1×5m)** | `131.41` | `220.57` | `271.53` | `145.53` | `482.39` | — |
| | **After (Median of 3×5m)** | **`96.44`** (`-26.6%`) | **`136.68`** (`-38.0%`) | **`171.48`** (`-36.8%`) | `101.99` | `198.17` | Measured (`Argon2id`) |
| **Dashboard Reads** (`3,000–3,001` reqs) | **Before (1×5m)** | `68.91` | `133.54` | `185.98` | `80.20` | `321.84` | `< 300 ms` p95 |
| | **After (Median of 3×5m)** | **`28.08`** (`-59.3%`) | **`63.27`** (`-52.6%`) | **`78.34`** (`-57.9%`) | `33.31` | `231.07` | **Yes (`63.27 < 300`)** |
| **Stock Reads** (`4,201` reqs) | **Before (1×5m)** | `32.19` | `62.67` | `96.46` | `37.79` | `312.72` | `< 300 ms` p95 |
| | **After (Median of 3×5m)** | **`9.37`** (`-70.9%`) | **`18.99`** (`-69.7%`) | **`30.01`** (`-68.9%`) | `11.05` | `164.48` | **Yes (`18.99 < 300`)** |
| **Order Contention** (`1,500–1,501` reqs) | **Before (1×5m)** | `63.23` | `128.07` | `181.98` | `67.74` | `370.47` | — |
| | **After (Median of 3×5m)** | **`30.33`** (`-52.0%`) | **`74.48`** (`-41.8%`) | **`90.31`** (`-50.4%`) | `31.63` | `175.53` | **Yes (`0` unexpected errs)** |
| **Overall Mixed (`~9,037` reqs / `302.83s`)** | **After Median** | Throughput: **`29.84 req/s`** | Unexpected Errors: **`0.00%`** | Reserved: **`600`** | Rejected (`409`): **`901`** | Post-Run Variance: **`$0.00`** | **Yes** |

Individual **After (`3 × 5m`)** run summaries (`erp-bench`):
- **Run 1 (`303.69s`, `29.76 req/s`):** Login `95.40 / 138.47 / 175.92`, Dashboard `28.08 / 62.41 / 76.61`, Stock `9.53 / 18.99 / 30.01`, Order Contention `30.61 / 72.77 / 90.31`.
- **Run 2 (`302.83s`, `29.84 req/s`):** Login `96.44 / 128.85 / 161.02`, Dashboard `27.46 / 63.27 / 78.34`, Stock `9.25 / 18.84 / 29.46`, Order Contention `30.33 / 74.48 / 89.25`.
- **Run 3 (`302.61s`, `29.86 req/s`):** Login `97.57 / 136.68 / 171.48`, Dashboard `28.30 / 65.82 / 82.38`, Stock `9.37 / 19.21 / 30.97`, Order Contention `30.24 / 75.78 / 91.67`.

**Post-Run 3 Verified Invariants:** `sales_orders = 12,400`, `inventory_transactions = 52,410`, `journal_lines = 100,040`, `negative_on_hand_rows = 0`, `negative_reserved_rows = 0`, `oversold_rows = 0`, `BENCH-CONTENTION` `on_hand = 4800.0000`, `reserved = 4800.0000`, `available = 0.0000`, Trial Balance balanced (`$1,244,523.00 = $1,244,523.00`), Inventory sub-ledger reconciled (`$0.00` variance).

---

## 3. Honest Regression Under Unthrottled 20-VU Lock Bursts (`30s` Stress Probe)

To avoid hiding negative trade-offs, we also preserve the earlier `30s` stress test where `20` VUs fired `15` unpaced `POST /sales/orders/` requests simultaneously against the single `BENCH-CONTENTION` SKU row:

| Scenario (`30s`, `~29.2–29.5 RPS`) | Baseline (`3` Workers) | Thread Trial (`3w×4t gthread`) | Optimized (`6` Workers + Indexes) | Honest Outcome |
|---|---|---|---|---|
| **Login (`13` reqs)** p50 / p95 / p99 | `87.70` / `317.89` / `405.39 ms` | `101.37` / `304.39` / `351.71 ms` | `104.61` / **`377.48`** / **`443.52 ms`** | **Worse (`+59.6 ms` p95, `+38.1 ms` p99)** |
| **Dashboard (`241` reqs)** p50 / p95 / p99 | `25.26` / `305.16` / `345.76 ms` | `30.10` / `275.43` / `412.70 ms` | `26.86` / **`281.11`** / `349.45 ms` | Improved p95 (`-7.9%`), flat p99 |
| **Stock Reads (`361` reqs)** p50 / p95 / p99 | `8.65` / `282.60` / `325.69 ms` | `10.01` / `222.34` / `386.86 ms` | `9.19` / **`253.44`** / `329.19 ms` | Improved p95 (`-10.3%`), flat p99 |
| **Order Contention (`300` reqs)** p50 / p95 / p99 | `194.88` / `378.41` / `414.48 ms` | `224.96` / `646.33` / **`841.09 ms`** | **`140.91`** / **`441.47`** / **`508.28 ms`** | **Mixed: p50 `-27.7%`, p95 `+63.1 ms` worse, p99 `+93.8 ms` worse** |

**Root-Cause Explanation ([ADR-0017](adr/0017-benchmark-tail-latency-and-worker-concurrency.md)):** Under an unthrottled `20`-VU burst hitting a single `SELECT ... FOR UPDATE` row, doubling Gunicorn processes (`6 -> 12` total across two replicas) admits twice as many concurrent transactions into PostgreSQL simultaneously instead of queueing briefly at Nginx/Gunicorn sockets, amplifying **row-lock convoying** and CPU run-queue contention with simultaneous `Argon2id` logins (`gthread` also suffered CPython GIL contention up to `841 ms` p99). Under steady `30 req/s` (`5 req/s` order arrival rate) over `5`-minute runs, lock demand never forms a backlog and persistent DB connections (`CONN_MAX_AGE=60`) plus composite covering indexes cut both read and write `p95`/`p99` by `37–70%`.

### SQL & ORM Micro-Benchmarks (`150,000+` Ledger Rows)

| Operation | Before Optimization | After Optimization | Delta |
|---|---|---|---|
| `get_trial_balance` (SQL `EXPLAIN ANALYZE`) | `49.33 ms` | `42.59 ms` | `-13.7%` |
| `get_trial_balance` (ORM Total) | `64.64 ms` | `45.12 ms` | `-30.2%` |
| `build_dashboard_summary` (ORM Total, `12` queries) | `61.53 ms` | `51.51 ms` | `-16.3%` |

---

## 4. Encrypted Backup/Restore, HA & Chaos Results

### A. Encrypted Benchmark-Scale Backup & Restore Drill (`scripts/backup_restore_drill.py`)
Executed directly against the benchmark-sized `erp_bench_db` (`12,400` orders, `52,410` inventory txs, `100,040` journal lines, `3,752` audit rows):
- **Storage & Encryption:** `pg_dump -Fc -Z 6` streamed off-volume to `./backups/erp_backup_erp_bench_db_<ts>.dump.enc` and encrypted at rest using **OpenSSL `AES-256-CBC` (`PBKDF2`, `100,000` iterations)** (`9,094,437` plaintext bytes -> `9,094,464` encrypted bytes in **`1.971 s`**). Plaintext dump bytes are never persisted to disk.
- **Measured RTO from Encrypted Archive:** **`7.190 s`** decrypt + `pg_restore` into fresh `erp_restore_drill` DB + **`4.052 s`** full parity/trigger/invariant checks = **`11.242 s` total RTO** (`7.051 s` on smaller demo seed).
- **Schedule, Retention & Honest RPO:** Scheduled `pg_dump -Fc` every `15 minutes` (retaining `24` hourly, `7` daily, `4` weekly encrypted archives off-volume) yields an honest **`<= 15 minutes` RPO**; PostgreSQL WAL archiving / PITR (`0–5s` RPO) is documented as a future production extension.
- **Verified Restored Integrity:** `100%` exact row-count parity across all `17` core tables, `72 CHECK`, `76 FK`, `41 PK`, `2` deferred GL constraint triggers, all `6` required triggers enabled (`O`), all `5` active negative tamper/unbalanced-GL SQL probes `BLOCKED`, Trial Balance balanced (`$1,244,523.00`), Inventory sub-ledger reconciled (`$744,523.00` = `$744,523.00`, variance `$0.00`).

### B. High Availability & Zero-Downtime Migration (`scripts/ha_and_migration_drill.py`)
- **Rolling Backend Restart (`backend` -> `backend-replica` under load):** **`74 / 74`** (`0` failures) in `33.75 s`.
- **Live Expand-and-Contract Migration (`sales.0002` nullable -> chunked backfill -> `sales.0003` NOT NULL + CHECK):** **`95 / 95`** total requests (`0` failures) in `6.44 s` with `9` legacy clients omitting `priority` (`"standard"`) and `9` new clients passing `"expedited"`.
- **Single-DB SPOF Limit:** The single PostgreSQL container remains a SPOF until a streaming standby + Patroni failover cluster is deployed (documented in [ADR-0016](adr/0016-multi-replica-backend-ha-and-postgresql-spof.md)).

### C. Chaos Engineering Suite (`scripts/chaos/run_chaos_suite.py`)
1. **Stop one backend replica:** `9 / 9` live requests served seamlessly via Nginx failover -> `0` failures -> automatic health recovery.
2. **Stop both backend replicas mid-order:** Clean JSON `503` (`error.code = "service_unavailable"`, valid `trace_id`, no HTML/stack traces); idempotent retry after recovery succeeded (`201`).
3. **Stop PostgreSQL mid-flow:** `/health` and `/api/v1/reporting/dashboard/` returned clean `503` (`database_unavailable` + `trace_id`); backend self-healed cleanly once `db` restarted without needing a backend restart.
4. **`SIGKILL` backend mid-goods-receipt & mid-production:** Replaying the same `Idempotency-Key`s produced exact-once persistence (`po_qty_received = 5.0000`, `wo_qty_produced = 2.0000`, zero double postings).
5. **Stop frontend, Prometheus, and Grafana:** Direct backend `/health` stayed `200`; all services recovered `200` healthy; post-chaos invariants held (`0` negative/oversold rows, Trial Balance balanced at `$1,043,618.90`, inventory valuation variance `$0.00`).