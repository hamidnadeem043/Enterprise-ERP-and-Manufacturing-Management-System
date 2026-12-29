# Operations Runbook — Enterprise ERP

## 1. Local Setup & One-Command Start

1. Copy `.env.example` to `.env` and replace every `CHANGE_ME_*` value with strong random secrets (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   ```
   Use `DJANGO_SETTINGS_MODULE=config.settings.dev` for local Docker testing with `seed_dev_users` (keep `DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,backend,backend-replica`).

2. Start PostgreSQL 16, dual backend replicas (`backend`, `backend-replica`), Nginx frontend proxy (`frontend`), Prometheus, and Grafana with one command:
   ```powershell
   docker compose up -d --build
   ```

3. Run migrations and idempotent seed/bootstrap commands:
   ```powershell
   docker compose exec -T backend python manage.py migrate
   docker compose exec -T backend python manage.py create_initial_admin
   docker compose exec -T backend python manage.py seed_demo_data
   docker compose exec -T backend python manage.py seed_dev_users
   ```

4. Verify healthy service endpoints:
   ```powershell
   docker compose ps
   curl.exe -fsS http://127.0.0.1:8080/health
   curl.exe -fsS http://127.0.0.1:9090/-/ready
   curl.exe -fsS http://127.0.0.1:3000/api/health
   ```
   Healthy stack: `db`, `backend`, `backend-replica`, `frontend`, `prometheus`, and `grafana` all report `(healthy)`; `db` exposes **no** host port.

---

## 2. Production Deployment & TLS Termination Overlay

- Production settings (`config/settings/prod.py`) fail fast on missing/placeholder secrets or wildcard `ALLOWED_HOSTS`, set `DEBUG=False`, enforce `SECURE_PROXY_SSL_HEADER`, `SECURE_SSL_REDIRECT=True` (with internal `/health` & `/metrics` exemptions for Docker probes and Prometheus), HSTS (`31536000s`), and `Secure; HttpOnly; SameSite=Strict` cookies.
- Test the production-like HTTPS reverse-proxy profile (`https://localhost:8443`) locally using an ephemeral self-signed certificate (stored in gitignored `infra/tls/certs/`):
  ```powershell
  .\backend\.venv\Scripts\python.exe scripts\tls_prod_drill.py
  ```
- In real production, mount CA-issued TLS certificates in front of Nginx/load balancer terminating TLS 1.2/1.3, rotate `DJANGO_SECRET_KEY`, `JWT_SIGNING_KEY`, `METRICS_AUTH_TOKEN`, and DB passwords quarterly, and configure external object storage backups + PostgreSQL WAL archiving.

---

## 3. Monitoring, SLOs, Alerts & Error Budgets

- **Metrics (`/metrics`):** Scraped every `15s` from both `backend:8000` and `backend-replica:8000` via bearer `METRICS_AUTH_TOKEN`. Exposes standard HTTP/DB metrics (`django_prometheus`), stock-operation timing histograms (`erp_stock_operation_duration_seconds`, `erp_stock_operations_total`), and live invariant gauges (`erp_negative_stock_balances`, `erp_unbalanced_posted_journals`).
- **Grafana (`http://localhost:3000`):** Provisioned 6-panel dashboard (`Enterprise ERP — API, Stock Ops & Database Overview` in `infra/grafana/dashboards/erp-overview.json`).
- **SLO Alert Rules (`infra/prometheus/alerts.yml`) & Error Budgets:** See [SLO & Error Budget Policy](slo-and-error-budget.md) (`>= 99.9%` availability, `p95 <= 250ms` standard API / `<= 150ms` stock ops, `100%` ledger/stock correctness).
- **Trace Correlation:** Run `.\backend\.venv\Scripts\python.exe scripts\verify_observability.py`, or filter logs by any user-facing `X-Trace-Id`:
  ```powershell
  docker compose logs backend backend-replica | Select-String "<trace_id>"
  ```

---

## 4. Backup, Restore & Disaster Recovery

- **Targets & Retention Policy (Honest & Verified):**
  - **RTO (Measured):** **`11.24 seconds`** on the benchmark-sized encrypted DB (`7.19s` AES-256 decrypt + `pg_restore` + `4.05s` automated parity/trigger/invariant checks; `~7.05s` on small demo seed). Target `<= 30 minutes` as database grows further.
  - **Schedule:** Automated every `15 minutes` via cron/scheduler streaming `pg_dump -Fc -Z 6` off-volume into gitignored `./backups/` (`backups/*.dump.enc`, encrypted via OpenSSL `AES-256-CBC` with PBKDF2 `100,000` iterations; plaintext dumps are never persisted or committed).
  - **Retention:** `24` hourly snapshots, `7` daily snapshots, and `4` weekly snapshots (oldest rotated automatically after checksum verification).
  - **RPO (Honest):** **`<= 15 minutes`** under scheduled `pg_dump -Fc` snapshots; single PostgreSQL node remains a SPOF until WAL streaming replication (`~0–5s` RPO) is enabled ([ADR-0016](adr/0016-multi-replica-backend-ha-and-postgresql-spof.md)).
  - **Encryption Key Storage & Recovery:**
    - `BACKUP_ENCRYPTION_KEY` is read strictly from runtime environment / untracked `.env` (never committed; `.env.example` contains only `CHANGE_ME_*`).
    - **Production Key Storage:** Store `BACKUP_ENCRYPTION_KEY` in a hardware-backed KMS / external Secrets Manager (AWS Secrets Manager, HashiCorp Vault, or Azure Key Vault) with strict IAM read access and dual-custodian break-glass escrow — **never** on the same host, Docker volume, or object-storage bucket as the `.dump.enc` archives.
    - **Loss of Passphrase Recovery:** If `BACKUP_ENCRYPTION_KEY` is permanently lost and no KMS replica/escrow exists, historical `.dump.enc` archives are **cryptographically unrecoverable** (`AES-256-CBC` with PBKDF2 `100k` cannot be brute-forced). Immediate mitigation is restoring from a live streaming replica or taking a fresh unencrypted logical snapshot while provisioning a rotated `BACKUP_ENCRYPTION_KEY` at once.
    - **Future Cipher Upgrade (Authenticated Encryption):** Current OpenSSL `AES-256-CBC` + PBKDF2 provides confidentiality but lacks built-in AEAD ciphertext authentication; migrating to **`age`** (X25519 public/private keys or scrypt with Poly1305 authentication) or **GPG** (`AES256` with MDC/AEAD) is planned so tampered or bit-rotted archives fail decryption deterministically with authenticated integrity verification.
  - **Automated Encrypted Backup & Restore-From-a-Copy Verification Drill:**
  ```powershell
  # Against clean demo stack (copies archive to external temp directory + restores from copy):
  .\backend\.venv\Scripts\python.exe scripts\backup_restore_drill.py
  # Restore from an explicit copied archive in another directory:
  .\backend\.venv\Scripts\python.exe scripts\backup_restore_drill.py --restore-from C:\restore-staging\erp_backup.dump.enc
  # Against isolated benchmark-sized stack (10k+ orders / 150k+ ledger rows):
  .\backend\.venv\Scripts\python.exe scripts\backup_restore_drill.py --project erp-bench --compose-file docker-compose.bench.yml
  ```
- **Manual Recovery from a `.dump` Snapshot:**
  1. Ensure `db` is running and healthy (`docker compose up -d --wait db`).
  2. Stop writers (`docker compose stop backend backend-replica`) so no partial state arrives mid-restore.
  3. Recreate target DB and restore:
     ```powershell
     Get-Content backups\erp_backup_<timestamp>.dump -AsByteStream -Raw | docker compose exec -T db sh -lc 'psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -c "DROP DATABASE IF EXISTS erp_db;" -c "CREATE DATABASE erp_db;" && pg_restore -Fc --no-owner --single-transaction --username "$POSTGRES_USER" --dbname erp_db'
     ```
  4. Re-grant `erp_app` table/sequence privileges, start `backend` & `backend-replica`, and run `get_trial_balance` + `get_inventory_valuation_report` sanity checks.
- **Future WAL / Point-in-Time Recovery (PITR):** Configure `wal_level = replica` and `archive_command` shipping segments to versioned encrypted object storage (e.g., `pgBackRest` / `WAL-G`) alongside a streaming standby replica.

---

## 5. Verification & Operational Drills

| Check / Drill | Command |
|---|---|
| Full Backend Suite on PostgreSQL 16 + Lint + SAST | `docker compose --profile test run --rm backend-test sh -c "flake8 . && bandit -r apps config -ll && pytest --cov=apps --cov=config --cov-report=term-missing"` |
| OpenAPI Contract & Schema Drift | `.\backend\.venv\Scripts\python.exe backend\manage.py spectacular --file docs\api\openapi.yaml --validate` + `frontend: npx vitest run contracts/consumer-contract.test.ts` |
| Backup & Restore Drill | `.\backend\.venv\Scripts\python.exe scripts\backup_restore_drill.py` |
| High-Volume Seed + k6 Load Benchmark | `.\backend\.venv\Scripts\python.exe scripts\run_k6_benchmark.py` |
| HA Rolling Restart + Expand-Contract Migration | `.\backend\.venv\Scripts\python.exe scripts\ha_and_migration_drill.py` |
| 5-Scenario Chaos Suite | `.\backend\.venv\Scripts\python.exe scripts\chaos\run_chaos_suite.py` |
| Prod-Like TLS Cookie Drill | `.\backend\.venv\Scripts\python.exe scripts\tls_prod_drill.py` |
