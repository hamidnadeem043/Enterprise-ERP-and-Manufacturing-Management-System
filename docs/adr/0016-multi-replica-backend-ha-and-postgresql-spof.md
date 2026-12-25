# ADR 0016: Multi-Replica Backend High Availability, Expand-and-Contract Migrations, and Single PostgreSQL SPOF

- **Status:** Accepted
- **Date:** 2026-12-25
- **Context:** Phase 9 reliability requires surviving backend instance restarts and schema migrations without downtime while being explicit about database availability boundaries.

## Decision

1. **Dual Stateless Backend Replicas Behind Nginx:**
   - Run two identical Gunicorn backend containers (`backend` and `backend-replica`) inside Docker Compose, both connected to PostgreSQL and scraped by Prometheus.
   - Configure `frontend/nginx.conf` with an explicit `upstream erp_backend` pool (`max_fails=1 fail_timeout=5s`, HTTP/1.1 `keepalive`) and `proxy_next_upstream error timeout invalid_header http_502 http_503 http_504`.
   - Because access tokens are stateless JWTs, refresh/blacklist/idempotency/audit state lives in PostgreSQL, and CSRF tokens use signed cookies (`HttpOnly`, `SameSite=Strict`), either backend container handles any request interchangeably.

2. **Expand-and-Contract Migrations + Backward-Compatible `/api/v1` Evolution:**
   - Zero-downtime schema additions follow two-step migrations:
     - **Expand (`0002`):** Add a nullable column (`null=True`, metadata-only lock in PostgreSQL 16) with application code supplying defaults safely for writes and fallback values for legacy `NULL` reads.
     - **Backfill & Contract (`0003`):** Non-transactional (`atomic = False`) chunked updates (`2,500` rows per batch) so table locks stay brief, followed by `NOT NULL` + `CHECK` constraint (`sales_order_valid_priority`).
   - API changes under `/api/v1` must remain additive and optional (e.g., optional `SalesOrder.priority` defaulting to `"standard"`), verified by OpenAPI schema regeneration and Schemathesis contract tests.

3. **Explicit Single Point of Failure (PostgreSQL 16) & Future Replica Architecture:**
   - The current Docker Compose MVP runs a **single PostgreSQL 16 instance (`db`)**. That single node remains a **Single Point of Failure (SPOF)**:
     - Restoring from the 15-minute `pg_dump -Fc` schedule yields a measured **RTO of ~7 seconds** on baseline volume (scaling linearly with dump size) and an honest **RPO of <= 15 minutes** (data written since the last completed dump is lost on unrecoverable volume loss).
     - Any planned or unplanned `db` restart pauses database-dependent writes (`503 Service Unavailable`) until PostgreSQL recovers.
   - **Future Production HA Database Option (Deferred Beyond MVP):**
     - Deploy a primary PostgreSQL 16 node with a warm streaming standby replica (`wal_level = replica`, `synchronous_commit = on` for RPO `0`, or `remote_write` / async for sub-second RPO), automated leader election via Patroni/etcd, and PgBouncer transaction pooling, reducing database RTO to `~15–30 seconds` automated failover and RPO to `0–5 seconds` with continuous WAL archiving to S3-compatible storage.

## Alternatives Considered

- **Single backend + blue/green Compose swap:** Rejected because single-container restarts drop active connections unless another backend is already warm in the Nginx upstream pool.
- **Synchronous PostgreSQL replication in Docker Compose MVP:** Deferred to keep local developer single-command startup lightweight while explicitly testing backend failover and DB outage recovery (`503`) cleanly.

## Consequences

- Rolling restarts (`docker compose restart backend` followed by `backend-replica`) and expand-and-contract migrations complete with zero failed requests under active HTTP load.
- The single-PostgreSQL SPOF and exact RTO/RPO boundaries are explicitly documented and exercised by automated backup/restore and chaos drills.
