# Enterprise ERP and Manufacturing Management System

Production-grade **Modular Monolith ERP** implementing the complete **order-to-cash** and manufacturing lifecycle with synthetic furniture-factory data (`Apex Timber & Furniture Works`):

`Customer Order` -> `Atomic Stock Reservation` -> `Purchase Requisition & Separation-of-Duties Approval` -> `Purchase Order & Goods Receipt` -> `BOM Work Order & Production` -> `Dispatch` -> `Customer Invoice, Payments & Balanced General Ledger`

---

## Tech Stack

- **Backend:** Python 3.12, Django 5.2 LTS, Django REST Framework, `drf-spectacular` (OpenAPI 3), SimpleJWT (in-memory short-lived access + `HttpOnly`/`SameSite=Strict` rotating refresh cookie + CSRF protection), Argon2id
- **Database:** PostgreSQL 16 (least-privilege app role on an internal-only Docker network, `SELECT ... FOR UPDATE`, immutable ledger & GL balance constraint triggers)
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Radix UI (`@radix-ui/react-*`), TanStack Table v8, TanStack Query, React Hook Form + Zod, Recharts, `lucide-react`, `react-i18next` (`en` LTR + `ur` RTL nav proof), Storybook + `@storybook/addon-a11y`
- **Observability:** `django-prometheus`, Prometheus (`/metrics`), Grafana, structured JSON logs with `X-Trace-ID`
- **Testing & CI:** `pytest`, `flake8`, `bandit`, `pip-audit`, Vitest + Testing Library + `axe-core` + OpenAPI contract suites, Playwright real-Chromium E2E + WCAG 2.2 AA `color-contrast`, `npm audit`, `gitleaks`, OWASP ZAP baseline, WCAG token verifier (`scripts/check_design_contrast.py`)

---

## Architecture Overview

The backend is a **modular monolith** (`backend/apps/`) with one Django app per bounded context:
`accounts`, `sales`, `inventory`, `procurement`, `manufacturing`, `finance`, `workflow`, `audit`, `reporting`.

- Cross-module interaction goes strictly through `services.py` / `selectors.py` or in-process domain handlers inside a single `transaction.atomic()` boundary.
- Versioned REST API under `/api/v1/` with OpenAPI spec committed at [docs/api/openapi.yaml](docs/api/openapi.yaml) and TypeScript types generated in [frontend/src/api/schema.d.ts](frontend/src/api/schema.d.ts).
- **Documentation:**
  - Architecture (C4 Context, Container, Component & ER Diagrams): [docs/architecture.md](docs/architecture.md)
  - Architecture Decision Records (`17` ADRs): [docs/adr/README.md](docs/adr/README.md)
  - API Versioning & Contract Policy: [docs/api/versioning-policy.md](docs/api/versioning-policy.md)
  - Performance, k6 & Resilience Report: [docs/performance-and-resilience.md](docs/performance-and-resilience.md)
  - SLOs, Alerts & Error Budgets: [docs/slo-and-error-budget.md](docs/slo-and-error-budget.md)
  - STRIDE Threat Model: [docs/security/threat-model.md](docs/security/threat-model.md)
  - Frontend Auth Lifecycle: [docs/security/frontend-auth-flow.md](docs/security/frontend-auth-flow.md)
  - Design System & WCAG Contrast Spec: [docs/design/design-system.md](docs/design/design-system.md)
  - Operations Runbook: [docs/runbook.md](docs/runbook.md)
  - Live Capstone Demo & Recovery Script: [docs/demo-script.md](docs/demo-script.md)
  - Signed Contribution Statement (Template): [docs/CONTRIBUTION_STATEMENT.md](docs/CONTRIBUTION_STATEMENT.md)

---

## Quick Start (One-Command Stack)

**Prerequisites:** Docker Engine / Docker Desktop with Compose v2, Git (line endings are enforced automatically via `.gitattributes`). Local tooling scripts and frontend suites additionally use Python 3.12+ and Node.js 20/22+.

1. Copy `.env.example` to `.env` and replace **every** `CHANGE_ME_*` value (never commit `.env`, and save without a UTF-8 BOM if editing on Windows):
   ```powershell
   Copy-Item .env.example .env
   ```
   - Generate two distinct 64+ character random strings for `DJANGO_SECRET_KEY` and `JWT_SIGNING_KEY` (for example with `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
   - Set strong `>= 12`-character non-common passwords for PostgreSQL (`POSTGRES_ADMIN_PASSWORD`, `POSTGRES_APP_PASSWORD`), initial admin (`ERP_INITIAL_ADMIN_PASSWORD`), and all 7 `ERP_DEV_*_PASSWORD` variables.
   - Keep `DJANGO_SETTINGS_MODULE=config.settings.dev` for local Docker testing with `seed_dev_users` (use `config.settings.prod` behind HTTPS termination in production).

2. **Recommended clean demo reset (one command — zero benchmark rows):**
   ```powershell
   .\scripts\dev.ps1 -Task demo
   # or on macOS / Linux:
   make demo
   ```
   This resets `erp_db`, builds and starts PostgreSQL, dual backend replicas, Nginx frontend, Prometheus, and Grafana, runs migrations, creates the initial admin (`create_initial_admin`), seeds synthetic furniture-factory demo data (`seed_demo_data`), and creates all 7 role users (`seed_dev_users`). Benchmark volume is kept isolated in a separate stack (`.\scripts\dev.ps1 -Task bench-up` / `make bench-up` using `docker-compose.bench.yml`).

3. Manual Compose step-by-step alternative:
   ```powershell
   docker compose up -d --build
   docker compose exec -T backend python manage.py migrate
   docker compose exec -T backend python manage.py create_initial_admin
   docker compose exec -T backend python manage.py seed_demo_data
   docker compose exec -T backend python manage.py seed_dev_users
   ```

4. Access services:
   - **Web App (Nginx + API proxy):** http://localhost:8080
   - **Backend Health:** http://127.0.0.1:8000/health
   - **Prometheus:** http://127.0.0.1:9090
   - **Grafana:** http://127.0.0.1:3000

---

## Role Logins (Dev Only)

`manage.py seed_dev_users` refuses to run unless `DEBUG=True` and non-production settings are active. Passwords are read from your local `.env` (no default credentials):

| Role | Username | `.env` Password Variable | Primary Scope |
|---|---|---|---|
| **Sales** | `dev_sales` | `ERP_DEV_SALES_PASSWORD` | Customers, sales order create/reserve/cancel, stock view |
| **Warehouse** | `dev_warehouse` | `ERP_DEV_WAREHOUSE_PASSWORD` | Stock balances, adjustments, receipts, PO goods receipt, order dispatch |
| **Procurement** | `dev_procurement` | `ERP_DEV_PROCUREMENT_PASSWORD` | Suppliers, requisitions, purchase orders |
| **Production** | `dev_production` | `ERP_DEV_PRODUCTION_PASSWORD` | BOM versions, work orders, production recording |
| **Finance** | `dev_finance` | `ERP_DEV_FINANCE_PASSWORD` | Invoices, customer payments, journal entries, periods, financial reports |
| **Manager** | `dev_manager` | `ERP_DEV_MANAGER_PASSWORD` | Cross-module operations, requisition approvals, period/ledger governance |
| **Admin** | `dev_admin` | `ERP_DEV_ADMIN_PASSWORD` | User lifecycle, account unlock, audit log, administrative actions |
| **Initial Admin** | `$ERP_INITIAL_ADMIN_USERNAME` | `ERP_INITIAL_ADMIN_PASSWORD` | Created by `manage.py create_initial_admin` (safe for initial prod bootstrap) |

---

## Verification Commands

```powershell
# Backend full suite on real PostgreSQL 16 + SAST + lint + coverage
docker compose --profile test run --rm backend-test sh -c "flake8 . && bandit -r apps config -ll && pytest --cov=apps --cov=config --cov-report=term-missing"

# Design tokens & WCAG AA contrast verification
python scripts/check_design_contrast.py

# Phase 9 operational, resilience & security drills (against running Compose stack)
python scripts/backup_restore_drill.py
python scripts/run_k6_benchmark.py
python scripts/ha_and_migration_drill.py
python scripts/chaos/run_chaos_suite.py
python scripts/verify_observability.py
python scripts/tls_prod_drill.py

# Frontend static checks, Vitest + axe + contract tests, build, Storybook, Playwright E2E
Set-Location frontend
npm run lint
npm run typecheck
npm test
npm run build
npm run build-storybook
npm audit --audit-level=high
npx playwright test
```

---

## Screenshot Gallery (Light, Dark & RTL)

Captured automatically by Playwright against the live Docker Compose stack using seeded synthetic furniture-factory data (`OAK-DINING-CHAIR`, `OAK-PLANK-8FT`, `CUST-NORDIC`, `WH-MAIN`).

| Screen | Light Theme | Dark Theme |
|---|---|---|
| **Login** | ![Login Light](docs/screenshots/login-light.png) | ![Login Dark](docs/screenshots/login-dark.png) |
| **Dashboard** | ![Dashboard Light](docs/screenshots/dashboard-light.png) | ![Dashboard Dark](docs/screenshots/dashboard-dark.png) |
| **Sales Orders** | ![Sales Orders Light](docs/screenshots/sales-orders-light.png) | ![Sales Orders Dark](docs/screenshots/sales-orders-dark.png) |
| **Order Detail (O2C Stepper)** | ![Order Detail Light](docs/screenshots/sales-order-detail-light.png) | ![Order Detail Dark](docs/screenshots/sales-order-detail-dark.png) |
| **Customers** | ![Customers Light](docs/screenshots/customers-light.png) | ![Customers Dark](docs/screenshots/customers-dark.png) |
| **Inventory & Stock** | ![Stock Light](docs/screenshots/stock-light.png) | ![Stock Dark](docs/screenshots/stock-dark.png) |
| **Procurement & Approvals** | ![Procurement Light](docs/screenshots/procurement-light.png) | ![Procurement Dark](docs/screenshots/procurement-dark.png) |
| **Work Orders & BOMs** | ![Work Orders Light](docs/screenshots/work-orders-light.png) | ![Work Orders Dark](docs/screenshots/work-orders-dark.png) |
| **Invoices & Payments** | ![Invoices Light](docs/screenshots/invoices-light.png) | ![Invoices Dark](docs/screenshots/invoices-dark.png) |
| **Journals & Periods** | ![Journals Light](docs/screenshots/journals-light.png) | ![Journals Dark](docs/screenshots/journals-dark.png) |
| **Financial Reports** | ![Reports Light](docs/screenshots/reports-light.png) | ![Reports Dark](docs/screenshots/reports-dark.png) |
| **Users & Audit Log** | ![Users & Audit Light](docs/screenshots/users-audit-light.png) | ![Users & Audit Dark](docs/screenshots/users-audit-dark.png) |

### Urdu Navigation & RTL Layout Proof

![Urdu RTL App Shell](docs/screenshots/app-shell-urdu-rtl.png)

---

## AI-Assisted Development Disclosure

In accordance with academic integrity requirements for **Software Architecture and Design (Project 5)**:

- **Tools Used:** Antigravity / Gemini coding assistant (used interactively inside the development workspace for scaffolding boilerplate views/serializers, generating synthetic furniture-factory fixture datasets, authoring test-matrix cases and Playwright/Vitest scaffolding, drafting Mermaid/SVG architecture diagrams, and assisting with debugging SQLite vs. PostgreSQL test environment issues and Nginx/OpenSSL TLS wiring).
- **Human Verification & Responsibility:** Every architectural decision (17 ADRs), PostgreSQL database trigger (`BEFORE UPDATE OR DELETE`, `DEFERRABLE INITIALLY DEFERRED` GL balance trigger), `SELECT ... FOR UPDATE` deterministic lock ordering, `Idempotency-Key` SHA-256 conflict semantics, STRIDE threat model mitigation, and performance/chaos measurement was reviewed, executed against live PostgreSQL 16 and Chromium instances, and validated directly in CI and manual stack runs. No external real personal, financial, or company data was supplied or generated.

---

## Oral Defense Guide (Per-Member Ownership Walkthrough)

| Role / Focus Area | Modules & Files to Explain | Key Design Invariants to Defend |
|---|---|---|
| **1. Architecture, Auth & Access Control** | `backend/config/settings/`, `backend/apps/accounts/`, `backend/apps/audit/`, `docs/adr/0001`–`0007` | Modular monolith boundaries; Argon2id + per-`(ip, username)` throttling + lockout & admin unlock; memory-only access JWT + `HttpOnly; Secure; SameSite=Strict` rotating refresh cookie + CSRF; deny-by-default RBAC & company-scoped IDOR protection; append-only `AuditLog` trigger (`audit.0002`) with field-level redaction. |
| **2. Inventory, Sales & Concurrency** | `backend/apps/inventory/`, `backend/apps/sales/`, `docs/adr/0008`–`0009` | Append-only `InventoryTransaction` ledger vs. `StockBalance` summary row; `transaction.atomic()` + sorted `(product_id, warehouse_id)` `SELECT ... FOR UPDATE` preventing negative/oversold stock and lock deadlocks; `SalesOrderLine` price snapshot (`Decimal`); `IdempotencyRecord` SHA-256 conflict detection (`409`). |
| **3. Procurement, Manufacturing & Finance** | `backend/apps/procurement/`, `backend/apps/manufacturing/`, `backend/apps/finance/`, `docs/adr/0010`–`0015` | Service + DB `CHECK` Separation of Duties (`requester != reviewer`, manual journal `created_by != posted_by`); versioned BOMs + DFS cycle guard; moving weighted-average cost inside locked receipts/production; automatic `DR=CR` GL postings (`finance.0002` deferred trigger) and exact sub-ledger-to-GL reconciliation (`$0.00` variance). |
| **4. Frontend SPA, Contracts, HA & Security Ops** | `frontend/src/`, `frontend/contracts/`, `frontend/tests/e2e/`, `docker-compose*.yml`, `infra/`, `scripts/` | Token-driven accessible UI (WCAG 2.2 AA verified via `check_design_contrast.py` + `axe-core`), OpenAPI 3 consumer scanner + provider JSON-Schema contract tests (`66` endpoints), dual backend replicas + Nginx failover, encrypted `pg_dump -Fc` backup/restore drill, `k6` 5-minute contention benchmarks, chaos recovery, Prometheus/Grafana SLOs, and `gitleaks`/ZAP CI gates. |
