# ADR-0003: Split Settings and Security-by-Default Configuration

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

Monolithic projects often leak development defaults (`DEBUG=True`, wildcard `ALLOWED_HOSTS`, weak secrets, permissive DRF defaults) into production when configuration lives in a single `settings.py`.

## Decision

- Split Django settings into `config/settings/base.py`, `dev.py`, `test.py`, and `prod.py`.
- Fail fast (`ImproperlyConfigured`) if required secrets (`DJANGO_SECRET_KEY`, `JWT_SIGNING_KEY`, `POSTGRES_APP_PASSWORD`) are missing; `prod.py` additionally rejects placeholder `CHANGE_ME_*` values, wildcard hosts, and missing `METRICS_AUTH_TOKEN`.
- Default DRF to `IsAuthenticated` + `JWTAuthentication` + `JSONRenderer` + rate throttling + centralized exception handling (`config.exceptions.custom_exception_handler`) returning a uniform `{error: {code, message, trace_id}}` payload.
- Configure Argon2id (`Argon2PasswordHasher`) as the primary password hasher, disable file uploads (`FILE_UPLOAD_MAX_MEMORY_SIZE = 0`), cap request bodies at 2 MiB, and enforce strict security headers (`X-Frame-Options: DENY`, `nosniff`, strict `Content-Security-Policy`, HSTS in `prod.py`).

## Alternatives Considered

1. **Single `settings.py` with `if DEBUG:` branches:** Rejected because accidental `DEBUG=True` or missing env checks easily disable security controls silently.
2. **AllowAny default permission with opt-in auth:** Rejected because forgetting a permission class on one new view creates an immediate broken-access-control vulnerability.

## Consequences

- **Positive:** Every new endpoint is authenticated and rate-limited by default; production misconfigurations fail loudly at startup.
- **Negative:** Developers must maintain a local `.env` copied from `.env.example` before booting `dev` or `prod`.
