# ADR-0005: Least-Privilege Database Role and Non-Root Container Hardening

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

Default Docker tutorials run containers as `root`, connect applications as the `postgres` superuser, and publish port `5432` to `0.0.0.0`. This amplifies the impact of any SQL injection, SSRF, or container escape.

## Decision

- Run `backend` (`erp` system user), `frontend` (`nginx` unprivileged user on port 8080), and `db` (`postgres` user) as non-root users.
- Pin exact container base image versions in `Dockerfile`s and `docker-compose.yml`.
- Do not publish PostgreSQL port `5432` to the host; keep `db` exclusively on the private `erp_internal` Docker bridge network.
- Initialize PostgreSQL with `infra/postgres/01-init-app-user.sh` to create a dedicated `erp_app` role (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT`) for the Django application, separate from `POSTGRES_ADMIN_USER`.
- Apply `no-new-privileges:true` and `cap_drop: [ALL]` on application and monitoring containers.

## Alternatives Considered

1. **Connecting Django as the `postgres` superuser:** Rejected because application compromise or query bugs could alter database roles, extensions, or host-level copy operations.
2. **Using `:latest` tags:** Rejected because builds become non-reproducible and bypass supply-chain review.

## Consequences

- **Positive:** Reduced blast radius across application, container, and database layers; deterministic builds.
- **Negative:** Changing `POSTGRES_APP_PASSWORD` after initial volume creation requires an explicit `ALTER ROLE` in PostgreSQL; image tags must be updated intentionally for patches.
