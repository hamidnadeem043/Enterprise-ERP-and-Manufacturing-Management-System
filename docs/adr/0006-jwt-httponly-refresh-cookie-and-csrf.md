# ADR-0006: Memory-Only JWT Access Token and HttpOnly CSRF-Protected Refresh Cookie

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

Storing JWTs in `localStorage` or `sessionStorage` exposes long-lived credentials to any XSS payload. Conversely, storing both access and refresh tokens solely in cookies without CSRF controls exposes endpoints to cross-site request forgery.

## Decision

- Issue short-lived JWT access tokens (`15 minutes`, configurable via `JWT_ACCESS_TOKEN_MINUTES`) in the JSON body of `/api/v1/accounts/auth/login/` and `/api/v1/accounts/auth/refresh/`. The frontend keeps the access token strictly in memory.
- Issue refresh tokens (`7 days`, configurable via `JWT_REFRESH_COOKIE_NAME`) exclusively as an `HttpOnly`, `Secure` (enabled in `base`/`prod`), `SameSite=Strict` cookie scoped to `Path=/api/v1/accounts/auth/`. Never return the refresh token in JSON responses.
- Enable `ROTATE_REFRESH_TOKENS=True` and `BLACKLIST_AFTER_ROTATION=True` in SimpleJWT; `/auth/refresh/` rotates the refresh token and blacklists the consumed `jti`, and `/auth/logout/` blacklists the active refresh token and clears the cookie.
- Protect `/auth/refresh/` and `/auth/logout/` with Django `@csrf_protect` requiring a matching `X-CSRFToken` header obtained from `/auth/csrf/` or `/auth/login/` (keeping `CSRF_COOKIE_HTTPONLY=True` so JS never reads cookies directly).
- Hash passwords with Argon2id, enforce Django's 12-character password validators, rate-limit `/auth/login/` (`5/minute` per IP), and temporarily lock accounts for `15 minutes` after `5` failed logins.

## Alternatives Considered

1. **Refresh token returned in JSON and stored in `localStorage`:** Rejected because XSS would allow persistent session hijacking.
2. **Cookie-only access token without Authorization header:** Rejected because API clients and OpenAPI Bearer flows work cleanly with `Authorization: Bearer <token>`, while keeping the access token non-persistent in browser memory.

## Consequences

- **Positive:** Protects refresh tokens from XSS exfiltration, prevents refresh replay via blacklisting, and blocks CSRF on cookie-authenticated endpoints.
- **Negative:** A browser tab reload clears the in-memory access token, requiring a silent `POST /api/v1/accounts/auth/refresh/` call (with CSRF header and HttpOnly cookie) on app bootstrap.

## Reverse Proxy & SameSite=Strict Confirmation

In production and Docker Compose (`frontend/nginx.conf`), the browser loads the SPA and issues API calls to `/api/v1/*` on the **exact same origin** (`https://<host>` in prod, `http://127.0.0.1:8080` locally). Nginx proxies `/api/` to `backend:8000` with `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto`. Because `/api/v1/accounts/auth/login/`, `/refresh/`, and `/logout/` share the same origin and scheme as the frontend, `SameSite=Strict` cookies (with `Path=/api/v1/accounts/auth/` and `Secure` over HTTPS TLS termination) are sent reliably on `fetch(..., { credentials: "include" })` while remaining blocked on cross-site requests.
