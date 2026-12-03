# ADR-0007: Deny-by-Default RBAC, Object-Level IDOR Checks, and Append-Only Audit Log

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

Enterprise ERP actions span distinct organizational duties (`sales`, `warehouse`, `procurement`, `production`, `finance`, `manager`, `admin`). Relying only on `IsAuthenticated` or `is_staff` leads to privilege escalation and horizontal IDOR bugs, while mutable audit tables allow attackers or insiders to erase traces.

## Decision

- Define explicit roles (`UserRole` enum) on `accounts.User` (`AUTH_USER_MODEL`) with UUID primary keys and `company_code` scoping.
- Enforce deny-by-default permissions via `RolePermission`: every protected view must explicitly declare `allowed_roles` or `allowed_roles_by_method`; views without an allow-list reject all requests (`403`).
- Enforce object-level authorization (`IsSelfOrAdminOrManager` and `company_code` scoping in `has_object_permission`) on `/api/v1/accounts/users/<id>/` so non-privileged users can only read their own record and never enumerate or modify peers.
- Implement `audit.AuditLog` as an append-only store enforced at three layers: model `save()`/`delete()`, queryset `update()`/`delete()`, and a PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`audit_auditlog_immutable`). Sensitive keys in `before_values` / `after_values` are redacted before persistence.

## Alternatives Considered

1. **Django `Group` permissions checked ad hoc inside views:** Rejected because implicit group strings are harder to audit in code review and easy to omit on new views.
2. **Application-only log files without a database `AuditLog` table:** Rejected because business workflows (approvals, stock, invoices) require queryable, correlated activity timelines and strong immutability guarantees.

## Consequences

- **Positive:** Clear role matrix, verifiable object-level isolation, and tamper-resistant security/business audit trail.
- **Negative:** Users needing multiple distinct operational duties in future phases would require migrating from a single `role` column to an explicit role-assignment table.
