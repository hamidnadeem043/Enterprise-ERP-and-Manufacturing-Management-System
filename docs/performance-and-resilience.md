# Performance, Scalability, and Resilience Report

All measurements below were captured directly against the isolated benchmark Docker Compose stack (`erp-bench` / `docker-compose.bench.yml`, PostgreSQL 16.6 Alpine, dual `Gunicorn` + `Django 5.2` replicas behind `Nginx`, `k6 v0.55.0`). No synthetic extrapolation or smoothed numbers are used.

---

## 1. Benchmark Targets vs. Capacity (`30 req/s` Is a Target, Not Measured Saturation)

- **Important Distinction:** **`30 req/s` is our benchmark workload arrival target (`constant-arrival-rate`), NOT the measured maximum capacity of the system.** Because `k6` paces virtual users strictly at `1/s` login + `10/s` dashboard + `14/s` stock reads + `5/s` contention orders (`30 req/s` total), sustaining `~29.8 req/s` demonstrates target-SLA headroom (`p95 < 70 ms` for reads) rather than saturation throughput.
- **Explicit SLA Targets (`5`-Minute Steady Mixed Workload):**
  - **Sustained Target Rate:** `30 req/s` nominal arrival target (`~9,036` requests per `5m` run, yielding `>= 300` logins and `1,500–4,200` API calls per scenario so `p99` is meaningful).
  - **Read Tail Latency:** `p95 < 300 ms` on `dashboard_reads` and `stock_reads`.
  - **Error & Correctness Bounds:** `0` unexpected `5xx`/`429` errors; `0` negative/oversold stock; `SUM(debit) == SUM(credit)`; inventory sub-ledger variance = `$0.00`.
- **Dataset (`manage.py seed_benchmark_data`):**
  - `10,000` -> `12,400` `SalesOrder` rows across runs
  - `50,007` -> `52,410` append-only `InventoryTransaction` ledger rows
  - `100,034` -> `100,040` double-entry `JournalLine` rows (`150,041` -> `152,450` total ledger rows)
  - Contention SKU `BENCH-CONTENTION` at `WH-BENCH` topped up to `1,200.0000` available units before each `5m` run (`2` units/order = `600` exact `201 Created` reservations + `~901` deterministic `409 insufficient_stock` rejections).

---

## 2. Combined Tuning Results (`3` Workers/`CONN_MAX_AGE=0` vs. `6` Workers/`CONN_MAX_AGE=60` + `0004` Indexes)

| Scenario (`reqs / 5m run`) | Before (`3w`, `CONN=0`, no `0004`) p50 / p95 / p99 | After (`6w`, `CONN=60`, `+0004`, Median of 3×5m) p50 / p95 / p99 | Avg / Max (After) | Target Met? |
|---|---|---|---|---|
| **Login (`301` reqs)** | `131.41` / `220.57` / `271.53 ms` | **`96.44` / `136.68` / `171.48 ms`** | `101.99` / `198.17 ms` | Measured (`Argon2id`) |
| **Dashboard (`3,000–3,001` reqs)** | `68.91` / `133.54` / `185.98 ms` | **`28.08` / `63.27` / `78.34 ms`** | `33.31` / `231.07 ms` | **Yes (`63.27 < 300`)** |
| **Stock Reads (`4,201` reqs)** | `32.19` / `62.67` / `96.46 ms` | **`9.37` / `18.99` / `30.01 ms`** | `11.05` / `164.48 ms` | **Yes (`18.99 < 300`)** |
| **Order Contention (`1,500–1,501` reqs)** | `63.23` / `128.07` / `181.98 ms` | **`30.33` / `74.48` / `90.31 ms`** | `31.63` / `175.53 ms` | **Yes (`0` unexpected errs)** |
| **Overall Mixed (`~9,037` / `302.83s`)** | `29.76 req/s` (`0.00%` errs) | **`29.84 req/s` (`0.00%` errs)** | `600` reserved / `901` `409` | **Yes** |

Individual `After (3 × 5m)` runs:
- **Run 1 (`303.69s`, `29.76 req/s`):** Login `95.40 / 138.47 / 175.92`, Dashboard `28.08 / 62.41 / 76.61`, Stock `9.53 / 18.99 / 30.01`, Order Contention `30.61 / 72.77 / 90.31`.
- **Run 2 (`302.83s`, `29.84 req/s`):** Login `96.44 / 128.85 / 161.02`, Dashboard `27.46 / 63.27 / 78.34`, Stock `9.25 / 18.84 / 29.46`, Order Contention `30.33 / 74.48 / 89.25`.
- **Run 3 (`302.61s`, `29.86 req/s`):** Login `97.57 / 136.68 / 171.48`, Dashboard `28.30 / 65.82 / 82.38`, Stock `9.37 / 19.21 / 30.97`, Order Contention `30.24 / 75.78 / 91.67`.

---

## 3. Controlled Index-Only Isolation (`6` Workers & `CONN_MAX_AGE=60` Held Constant)

To isolate what **`finance.0004` and `inventory.0004` alone** contributed vs. the Gunicorn worker & connection tuning, we held `BENCH_GUNICORN_WORKERS=6` and `BENCH_CONN_MAX_AGE=60` identical and ran back-to-back `5`-minute `k6` runs plus warmed 7-iteration SQL/ORM timings before and after applying only those two index migrations:

| Controlled Variable (`6w`, `CONN_MAX_AGE=60` constant) | Without `0004` Indexes (`5m`, `9,035` reqs) | With `0004` Indexes (`5m`, `9,037` reqs) | Honest Index-Only Effect |
|---|---|---|---|
| **Login** (`301` reqs) p50 / p95 / p99 | `100.65` / `142.61` / `172.95 ms` | `103.07` / `158.45` / `182.87 ms` | Flat / `+2.4 to +15.8 ms` jitter |
| **Dashboard** (`3,001` reqs) p50 / p95 / p99 | `28.76` / `66.53` / `86.63 ms` | `29.61` / `69.40` / `95.09 ms` | **No HTTP improvement** (`+0.8 to +8.5 ms` variance) |
| **Stock Reads** (`4,200–4,201` reqs) p50 / p95 / p99 | `9.63` / `21.67` / `32.66 ms` | `10.08` / `22.33` / `37.20 ms` | **No HTTP improvement** (`+0.4 to +4.5 ms` variance) |
| **Order Contention** (`1,500–1,501` reqs) p50 / p95 / p99 | `31.76` / `74.72` / `92.66 ms` | `32.14` / `78.20` / `89.58 ms` | Slight insert overhead (`+3.5 ms` p95) |
| **SQL `EXPLAIN ANALYZE` (`get_trial_balance`)** | `42.357 ms` (`Parallel Seq Scan`) | `46.207 ms` (`Parallel Seq Scan`) | Planner stays on Seq Scan (100% single-company match) |
| **ORM Median (7× warmed): `get_trial_balance`** | `37.29 ms` | `38.52 ms` | Neutral on 100%-posted single company |
| **ORM Median (7× warmed): `get_inventory_valuation`** | `31.38 ms` | `32.21 ms` | Neutral |
| **ORM Median (7× warmed): `build_dashboard_summary`** | `21.07 ms` | `23.29 ms` | Neutral |

### Correct Attribution of Performance Gains
1. **Worker Count (`3 -> 6` per replica) + Persistent Connections (`CONN_MAX_AGE: 0 -> 60`):** Accounted for **virtually all** of the `~50–70%` HTTP latency improvement on `dashboard_reads` (`68.91 -> 28.76 ms` p50), `stock_reads` (`32.19 -> 9.63 ms` p50), `order_contention` (`63.23 -> 31.76 ms` p50), and `login` (`131.41 -> 100.65 ms` p50), by eliminating worker queueing and per-request PostgreSQL TCP/auth setup overhead.
2. **Composite Indexes (`finance.0004`, `inventory.0004`):** Did **not** accelerate steady-state `k6` HTTP endpoints or single-company `get_trial_balance`, because on a single-company synthetic ledger where `~100%` of `JournalEntry` rows share `company_code='DEFAULT' AND status='posted'`, PostgreSQL correctly prefers `Parallel Seq Scan` over random index probes. Those indexes are retained for future multi-company / multi-status selectivity (<10–15% row fraction), not credited for the observed `5m` HTTP speedup.

---

## 4. Honest Regression Under Unthrottled 20-VU Lock Bursts (`30s` Stress Probe)

Preserved below is the earlier `30s` stress test where `20` VUs fired `15` unpaced `POST /sales/orders/` requests all at once against the single `BENCH-CONTENTION` row:

| Scenario (`30s`, `~29.2–29.5 RPS`) | Baseline (`3` Workers) | Thread Trial (`3w×4t gthread`) | Tuned (`6` Workers + Indexes) | Honest Outcome |
|---|---|---|---|---|
| **Login (`13` reqs)** p50 / p95 / p99 | `87.70` / `317.89` / `405.39 ms` | `101.37` / `304.39` / `351.71 ms` | `104.61` / **`377.48`** / **`443.52 ms`** | **Worse (`+59.6 ms` p95, `+38.1 ms` p99)** |
| **Dashboard (`241` reqs)** p50 / p95 / p99 | `25.26` / `305.16` / `345.76 ms` | `30.10` / `275.43` / `412.70 ms` | `26.86` / **`281.11`** / `349.45 ms` | Improved p95 (`-7.9%`), flat p99 |
| **Stock Reads (`361` reqs)** p50 / p95 / p99 | `8.65` / `282.60` / `325.69 ms` | `10.01` / `222.34` / `386.86 ms` | `9.19` / **`253.44`** / `329.19 ms` | Improved p95 (`-10.3%`), flat p99 |
| **Order Contention (`300` reqs)** p50 / p95 / p99 | `194.88` / `378.41` / `414.48 ms` | `224.96` / `646.33` / **`841.09 ms`** | **`140.91`** / **`441.47`** / **`508.28 ms`** | **Mixed: p50 `-27.7%`, p95 `+63.1 ms` worse, p99 `+93.8 ms` worse** |

**Root Cause ([ADR-0017](adr/0017-benchmark-tail-latency-and-worker-concurrency.md)):** Doubling workers (`6 -> 12`) under simultaneous hot-row bursts admits more concurrent `SELECT ... FOR UPDATE` waiters into PostgreSQL at once, creating **row-lock convoying** and competing with CPU-bound `Argon2id` logins (`gthread` also hits CPython GIL overhead). Under steady `30 req/s` (`5 req/s` orders), arrivals clear without forming lock queues.

---

## 5. Encrypted Backup/Restore, HA & Chaos Results

### A. Encrypted Backup & Restore-From-Copy Drill (`scripts/backup_restore_drill.py`)
- **Passphrase Source:** Read strictly from untracked `BACKUP_ENCRYPTION_KEY` environment / `.env` (never committed; validated against empty or `CHANGE_ME_*` placeholders). See [runbook.md](runbook.md) for KMS/Vault storage, loss recovery, and future `age`/GPG authenticated encryption.
- **Benchmark DB (`erp_bench_db`, `12,400` orders, `52,410` inventory txs, `100,040` journal lines):** Encrypted `AES-256-CBC` (`PBKDF2`, `100,000` iter) archive `backups/erp_backup_erp_bench_db_<ts>.dump.enc` (`9,094,437 -> 9,094,464` bytes in **`1.971 s`**) restored into fresh `erp_restore_drill` in **`11.242 s` total RTO** (`7.190 s` decrypt+restore + `4.052 s` verify).
- **Restore-From-External-Copy Proof (Clean Demo DB):** Copied `erp_backup_erp_db_*.dump.enc` into an isolated host temp directory (`%TEMP%\erp_ext_backup_copy_test\`), verified identical `SHA-256` (`122cd8e7...eab268b`), and restored cleanly solely from that copied file in **`6.998 s` total RTO** (`7.270 s` on inline copy pass), matching all `17` table counts, `72 CHECK`, `76 FK`, `41 PK`, all `6` triggers (`O`), `5` tamper probes `BLOCKED`, balanced TB, and `$0.00` inventory variance.
- **Schedule, Retention & Honest RPO:** `15-minute` encrypted `pg_dump -Fc` snapshots (`24` hourly / `7` daily / `4` weekly) -> **`<= 15 minutes` RPO** (WAL/PITR documented as future `0–5s` upgrade).

### B. High Availability & Zero-Downtime Migration (`scripts/ha_and_migration_drill.py`)
- **Rolling Backend Restart (`backend` -> `backend-replica` under load):** **`74 / 74`** (`0` failures) in `33.75 s`.
- **Live Expand-and-Contract Migration (`sales.0002` -> `sales.0003`):** **`95 / 95`** total requests (`0` failures) in `6.44 s`.
- **Single-DB SPOF Limit:** Single PostgreSQL container remains a SPOF until streaming replication + Patroni is deployed ([ADR-0016](adr/0016-multi-replica-backend-ha-and-postgresql-spof.md)).

### C. Chaos Engineering Suite (`scripts/chaos/run_chaos_suite.py`)
1. **Stop one backend replica:** `9 / 9` requests served via Nginx failover (`0` failures).
2. **Stop both backend replicas mid-order:** Clean JSON `503` + `trace_id`; idempotent retry succeeded (`201`).
3. **Stop PostgreSQL mid-flow:** Clean `503 database_unavailable` + `trace_id`; automatic self-healing on restart.
4. **`SIGKILL` mid-receipt / mid-production:** Replayed `Idempotency-Key` applied once (`po_qty_received = 5.0000`, `wo_qty_produced = 2.0000`).
5. **Stop frontend, Prometheus, and Grafana:** Backend `/health` stayed `200`; all recovered healthy; invariants exact (`$0.00` variance).
