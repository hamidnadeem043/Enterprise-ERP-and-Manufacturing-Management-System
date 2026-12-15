# Enterprise ERP and Manufacturing Management System

Production-grade **Modular Monolith** ERP covering the complete **order-to-cash** and manufacturing lifecycle (Customer Order -> Stock Reservation -> Purchase Requisition & Approval -> Purchase Order -> Goods Receipt -> BOM Work Order & Production -> Dispatch -> Invoice & Balanced General Ledger).

> **Build Status:** Phase 7 complete (`finance` CoA, open/closed accounting periods, immutable double-entry ledger with PostgreSQL commit-balance triggers, moving weighted-average inventory valuation, atomic GL postings across all stock movements, sequential 1:1 customer invoicing with tax & reversal voiding, partial/full AR payments with overpayment lock, trial balance/account ledger/AR aging/inventory valuation reports, and manual journal workflow with DB-enforced separation of duties).

## Tech Stack

- **Backend:** Python 3.12, Django 5.2 LTS, Django REST Framework, `drf-spectacular` (OpenAPI 3), SimpleJWT, Argon2id
- **Database:** PostgreSQL 16 (least-privilege application role, internal network only)
- **Frontend:** React 18, TypeScript, Vite (served via non-root Nginx)
- **Observability:** `django-prometheus`, Prometheus, Grafana, structured JSON logs with `X-Trace-Id`
- **CI/CD & Security:** GitHub Actions (`pytest`, `flake8`, `bandit`, `pip-audit`, ESLint, `tsc --noEmit`, `npm audit`)

## Architecture Overview

The backend is structured as a **modular monolith** (`backend/apps/`), with one Django app per domain module:
`accounts`, `sales`, `inventory`, `procurement`, `manufacturing`, `finance`, `workflow`, `audit`, `reporting`.

- Modules communicate strictly through `services.py` / `selectors.py` or in-process domain events inside `transaction.atomic()`.
- API endpoints are versioned under `/api/v1/`.
- See [docs/adr/](docs/adr/) for Architecture Decision Records, [docs/security/threat-model.md](docs/security/threat-model.md) for the STRIDE threat model, and [docs/runbook.md](docs/runbook.md) for operations.

## Quick Start

1. Copy the environment template and set strong secrets:
   ```bash
   cp .env.example .env
   ```
   Replace every `CHANGE_ME_*` value before starting (generate keys with `python -c "import secrets; print(secrets.token_urlsafe(64))"`).

2. Start the stack with one command:
   ```bash
   docker compose up -d --build
   ```

3. Endpoints:
   - Frontend: `http://localhost:8080`
   - Backend Health: `http://127.0.0.1:8000/health`
   - Prometheus: `http://127.0.0.1:9090`
   - Grafana: `http://127.0.0.1:3000`

## Local Development & Verification

```bash
# Linux / macOS
make lint
make test

# Windows PowerShell
.\scripts\dev.ps1 -Task lint
.\scripts\dev.ps1 -Task test
```
