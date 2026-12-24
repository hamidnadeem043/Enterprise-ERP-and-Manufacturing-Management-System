# Frontend Authentication & Authorization Architecture

This document defines the client-side authentication lifecycle, token storage rules, CSRF protection, and centralized error handling required before implementing Phase 8 screens.

---

## 1. Memory-Only Access Token & Cookie Storage Model

- **Access JWT (`15 minute` lifetime):** Stored **strictly in module-scoped JavaScript memory** (`frontend/src/auth/tokenStore.ts`). It is **never** written to `localStorage`, `sessionStorage`, IndexedDB, or non-HttpOnly cookies, eliminating XSS persistence across tabs/reloads.
- **Refresh JWT (`7 day` lifetime, rotated & blacklisted on use):** Stored **only** in the backend-issued `HttpOnly`, `Secure` (in production HTTPS), `SameSite=Strict` cookie (`erp_refresh_token`) scoped to `Path=/api/v1/accounts/auth/`. Frontend JavaScript never reads or handles the refresh token string directly.
- **Same-Origin Proxy:** All frontend API requests go to relative `/api/v1/...` routes proxied by Nginx (`frontend/nginx.conf`) or Vite dev server (`frontend/vite.config.ts`) to `backend:8000`, so `SameSite=Strict` cookies attach cleanly on auth requests without cross-origin CORS wildcards.

---

## 2. Exact Request & Lifecycle Sequence

```text
App Boot / Page Reload
   │
   ▼
AuthProvider mounts (status = "initializing")
   │
   ├─► 1. GET /api/v1/accounts/auth/session/  (non-mutating, throttled; returns 200 {"authenticated": bool})
   │        ├─ false -> clearAccessToken(), status = "unauthenticated" -> /login (zero spurious 401s)
   │        └─ true  -> GET /api/v1/accounts/auth/csrf/
   │                 -> POST /api/v1/accounts/auth/refresh/
   │                    Headers: X-CSRFToken: <csrf_token>, Cookie: erp_refresh_token (HttpOnly)
   │
   ├── 200 OK ──► setAccessToken(res.access), setUser(res.user), status = "authenticated"
   │
   └── false / 401/403 ─► clearAccessToken(), setUser(null), status = "unauthenticated" -> /login
```

### 2.1 Login (`POST /api/v1/accounts/auth/login/`)
1. User submits `{ username, password }` over `/login`.
2. On `200 OK`, backend returns `{ access, csrfToken, user }` and sets the `HttpOnly` `erp_refresh_token` cookie.
3. Client saves `access` in `tokenStore` (memory only), relies on `csrftoken` cookie / `ensureCsrfToken()`, populates `AuthContext.user`, and navigates to `/`.

### 2.2 Logout (`POST /api/v1/accounts/auth/logout/`)
1. Ensure fresh CSRF token (`ensureCsrfToken()` calling `/api/v1/accounts/auth/csrf/` if missing).
2. Send `POST /api/v1/accounts/auth/logout/` with `X-CSRFToken` header and `credentials: "same-origin"`.
3. Backend blacklists the refresh token and clears the `erp_refresh_token` cookie.
4. Client **unconditionally** calls `clearAccessToken()`, clears React Query cache (`queryClient.clear()`), clears user state, and redirects to `/login` even if the network call fails.

---

## 3. Single-Flight Refresh & Central `401` / `403` Handling

The central fetch wrapper (`frontend/src/api/client.ts`) wraps all `/api/v1/*` calls:

1. **Attach Credentials:** Adds `Authorization: Bearer <inMemoryToken>` when available and `credentials: "same-origin"`. Mutating auth requests (`POST /refresh/`, `POST /logout/`) always attach `X-CSRFToken`.
2. **Central `401 Unauthorized` Interceptor:**
   - Excludes `/accounts/auth/login/`, `/accounts/auth/refresh/`, and `/accounts/auth/csrf/` from automatic retry loops.
   - Uses a **single-flight promise (`inflightRefresh` in `refreshAccessToken()`)** so if multiple parallel queries fail with `401` simultaneously, only **one** `POST /api/v1/accounts/auth/refresh/` request runs (preventing false reuse/blacklisting under token rotation).
   - If silent refresh succeeds, updates in-memory `access` token and replays each queued request once with the new Bearer token.
   - If refresh returns `401`/`403`, clears in-memory state + query cache and triggers `configureApiAuthHandlers({ onUnauthorized })` -> `/login`.
3. **Central `403 Forbidden` Handling:**
   - Does **not** trigger token refresh or log the user out.
   - Throws typed `ApiError(403, code, message, traceId)` and invokes `onForbidden`. Navigation/route-level `403` responses render `<AccessDeniedPage />`; action-level `403` responses display `<TraceErrorBanner />` with `trace_id`.
4. **Error Envelope Normalization:**
   - Every failed API response parses `{ error: { code, message, trace_id, details } }` into escaped plain-text state (zero `dangerouslySetInnerHTML`) so every UI error displays a copyable `trace_id` for audit/log correlation.
