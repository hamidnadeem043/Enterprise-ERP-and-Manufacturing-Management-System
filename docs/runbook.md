# Operations Runbook — Enterprise ERP

## 1. Local Setup & One-Command Start

1. Copy `.env.example` to `.env` and replace all `CHANGE_ME_*` values with strong random secrets:
   ```bash
   cp .env.example .env
   python -c "import secrets; print(secrets.token_urlsafe(64))"
   ```
2. Start the full stack (PostgreSQL, Django, React/Nginx, Prometheus, Grafana):
   ```bash
   docker compose up -d --build
   ```
   Or via `Makefile` / PowerShell:
   ```bash
   make run
   # Windows PowerShell:
   .\scripts\dev.ps1 -Task run
   ```
3. Verify the stack is healthy:
   ```bash
   docker compose ps
   docker compose exec backend python manage.py migrate
   curl -fsS http://127.0.0.1:8080/health
   curl -fsS http://127.0.0.1:8000/health
   curl -fsS http://127.0.0.1:9090/-/ready
   curl -fsS http://127.0.0.1:3000/api/health
   ```
   Healthy output looks like:
   - `docker compose ps`: all 5 services (`db`, `backend`, `frontend`, `prometheus`, `grafana`) show `Up` (with `db` and `backend` showing `(healthy)`), and `db` has **no** host port mapping.
   - `curl -fsS http://127.0.0.1:8080/health` and `:8000/health`: `{"status": "ok", "database": "ok"}`
   - `curl -fsS http://127.0.0.1:9090/-/ready`: `Prometheus Server is Ready.`
   - `curl -fsS http://127.0.0.1:3000/api/health`: `{"database":"ok", ...}`
   - Frontend shell: `http://localhost:8080`
   - Prometheus: `http://localhost:9090`
   - Grafana: `http://localhost:3000`

4. Bootstrap the initial admin user from environment variables (set real `ERP_INITIAL_ADMIN_*` values in `.env`, never `CHANGE_ME_*`):
   ```powershell
   docker compose exec backend python manage.py create_initial_admin
   ```

4. Run the PostgreSQL-backed test suite (uses the isolated `test` Compose profile and a throwaway `erp_test_throwaway` database, leaving the production `backend` image and `erp_db` untouched):
   ```powershell
   docker compose --profile test build backend-test
   docker compose --profile test run --rm backend-test pytest -m postgres
   docker compose --profile test run --rm backend-test pytest --cov=apps --cov=config --cov-report=term-missing
   ```

## 2. Production Deployment & TLS Termination

- Set `DJANGO_SETTINGS_MODULE=config.settings.prod` in the production `.env`.
- Provide real `DJANGO_ALLOWED_HOSTS` (comma-separated, no wildcards), strong `DJANGO_SECRET_KEY`, `JWT_SIGNING_KEY`, `POSTGRES_APP_PASSWORD`, and `METRICS_AUTH_TOKEN`.
- Place a TLS-terminating reverse proxy (Nginx, Caddy, or cloud load balancer) in front of the `frontend` (`8080`) / `backend` (`8000`) containers:
  - Terminate TLS 1.2+ / 1.3 at the proxy.
  - Forward `X-Forwarded-Proto: https` and `Host` headers.
  - Django `prod.py` enforces `SECURE_PROXY_SSL_HEADER`, `SECURE_SSL_REDIRECT=True`, HSTS (1 year), and `Secure` + `Strict` cookies.
- Never publish PostgreSQL port `5432` outside `erp_internal`.

## 3. Monitoring & Service Level Objectives (SLOs)

Target SLOs (verified in Phase 9 benchmark):
1. **Availability:** `>= 99.9%` successful `/health` and non-5xx API responses over a rolling 30-day window.
2. **Latency:** `p95 <= 250ms` and `p99 <= 500ms` for standard API reads/writes under nominal load.
3. **Correctness:** `0` negative inventory balances and `0` unbalanced general ledger journal entries (`SUM(debit) == SUM(credit)`).

Metrics are scraped from `/metrics` by Prometheus and visualized in Grafana (`Enterprise ERP — API & Database Overview` dashboard). Logs are emitted to stdout as single-line JSON with `trace_id`.

## 4. Backup & Restore Objectives (To Be Tested in Phase 9)

- **RPO (Recovery Point Objective):** `<= 15 minutes` (scheduled `pg_dump` / WAL archiving target).
- **RTO (Recovery Time Objective):** `<= 30 minutes` for full PostgreSQL restore and service verification.
- Backup and restore scripts and drill evidence will be completed and verified in Phase 9.
