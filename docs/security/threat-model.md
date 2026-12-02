# STRIDE Threat Model — Enterprise ERP & Manufacturing Management System

This living threat model is mapped to OWASP Top 10 and updated with each build phase.

## Scope & Trust Boundaries (Phase 1 Baseline)

1. **Browser <-> Frontend Nginx (`127.0.0.1:8080` / Production Reverse Proxy):** Untrusted public/client traffic enters over HTTPS (TLS terminated at reverse proxy in production).
2. **Frontend Nginx <-> Django Backend (`backend:8000`):** Internal Docker bridge (`erp_internal`). API calls under `/api/v1/*` and `/health`.
3. **Django Backend <-> PostgreSQL (`db:5432`):** Internal Docker bridge (`erp_internal`). Not exposed on host ports. Connected as least-privilege `erp_app` role.
4. **Prometheus <-> Django `/metrics`:** Internal scrape authenticated via `METRICS_AUTH_TOKEN` bearer token when enabled.

## STRIDE Analysis (Phase 1 Controls)

| Category | Threat | Mitigation Implemented / Planned | OWASP Mapping |
|---|---|---|---|
| **Spoofing** | Forged identity or weak credentials | Deny-by-default DRF (`IsAuthenticated`), Argon2id password hashing, 12-char validator, short-lived JWT + HttpOnly refresh cookie (Phase 2). | A07 Identification & Authentication Failures |
| **Tampering** | Modified API requests, SQL injection, or schema bypass | Strict DRF serializer validation, ORM-only queries, `transaction.atomic()` + `select_for_update()` (Phases 3–7), append-only audit & stock ledgers. | A03 Injection, A04 Insecure Design |
| **Repudiation** | Unattributed approvals, stock edits, or logins | Request `X-Trace-Id` correlation, structured JSON logs with user ID, append-only audit log (Phase 2+). | A09 Security Logging & Monitoring Failures |
| **Information Disclosure** | Stack traces, SQL errors, secret leakage in logs/endpoints | Centralized exception handler (`trace_id` only, no internals), log secret redaction (`REDACTED_KEYS`), `DEBUG=False` in test/prod, `/metrics` bearer token protection, DB not exposed publicly. | A01 Broken Access Control, A02 Cryptographic Failures, A05 Security Misconfiguration |
| **Denial of Service** | Request flooding, oversized payloads | DRF `AnonRateThrottle` / `UserRateThrottle`, 2 MiB `DATA_UPLOAD_MAX_MEMORY_SIZE`, `FILE_UPLOAD_MAX_MEMORY_SIZE=0`, Gunicorn request timeout. | A04 Insecure Design, A05 Security Misconfiguration |
| **Elevation of Privilege** | Container breakout, DB superuser misuse, IDOR, self-approval | Non-root containers, `cap_drop: ALL`, `no-new-privileges`, least-privilege `erp_app` DB role, RBAC + object-level checks + separation of duties (Phases 2 & 5). | A01 Broken Access Control |

## Open Items for Upcoming Phases
- Phase 2: Document JWT refresh cookie CSRF threat, login lockout brute-force defense, and RBAC permission matrix.
- Phase 3–7: Document race-condition / double-spend threats on inventory reservation, idempotency replay, separation-of-duties bypass, and ledger imbalance.
