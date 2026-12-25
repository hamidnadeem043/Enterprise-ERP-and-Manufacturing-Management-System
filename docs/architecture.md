# System Architecture & Entity-Relationship Design

This document captures the implemented architecture of the **Enterprise ERP & Manufacturing Management System** (`Apex Timber & Furniture Works`), using C4-style views and PostgreSQL 16 entity-relationship mappings.

---

## 1. C4 Level 1 — System Context Diagram

```mermaid
flowchart LR
    sales["Sales Rep / Manager"]
    warehouse["Warehouse Clerk"]
    procurement["Procurement Officer"]
    production["Production Planner"]
    finance["Finance Controller"]
    admin["System Administrator"]
    ops["SRE / Operator"]

    erp["Enterprise ERP & Manufacturing System<br/>React 18 SPA + Django 5.2 Modular Monolith + PostgreSQL 16"]

    sales -->|"Sales orders & customers (HTTPS/JSON)"| erp
    warehouse -->|"Receipts, stock queries & dispatch"| erp
    procurement -->|"Suppliers, requisitions & POs"| erp
    production -->|"BOMs, work orders & production"| erp
    finance -->|"Invoices, AR payments, GL journals & reports"| erp
    admin -->|"User RBAC lifecycle, unlocks & audit log"| erp
    ops -->|"Health probes, Prometheus metrics & Grafana dashboards"| erp
```

---

## 2. C4 Level 2 — Container Diagram

```mermaid
flowchart TB
    browser["User Browser<br/>React 18 + Vite + TS (In-Memory JWT + Cookies)"]

    subgraph docker["Docker Compose Internal Network (erp_internal)"]
        tls["TLS Termination Proxy (prod-tls profile)<br/>Nginx 1.27 Alpine (:8443 TLS 1.2/1.3)"]
        fe["Frontend Web & Reverse Proxy<br/>Nginx Unprivileged (:8080)<br/>Health-based upstream failover + /api proxy"]
        be1["Backend Primary (backend:8000)<br/>Django 5.2 + DRF + Gunicorn (6 workers)"]
        be2["Backend Replica (backend-replica:8000)<br/>Django 5.2 + DRF + Gunicorn (6 workers)"]
        db[("PostgreSQL 16.6 Alpine (:5432, internal only)<br/>Least-privilege erp_app user + Triggers + CHECKs")]
        prom["Prometheus v3.0 (:9090)<br/>Scrapes /metrics + evaluates 7 SLO alert rules"]
        graf["Grafana OSS 11.4 (:3000)<br/>6-panel ERP API, Stock & DB Dashboard"]
    end

    browser -->|"HTTPS (:8443) or Local HTTP (:8080)"| tls
    tls -->|"Static UI"| fe
    tls -->|"/api/* & /health"| be1
    tls -->|"/api/* & /health"| be2
    browser -->|"Local HTTP (:8080)"| fe
    fe -->|"/api/* & /health (upstream erp_backend)"| be1
    fe -->|"/api/* & /health (upstream erp_backend)"| be2
    be1 -->|"ORM SQL (CONN_MAX_AGE=60, SELECT FOR UPDATE)"| db
    be2 -->|"ORM SQL (CONN_MAX_AGE=60, SELECT FOR UPDATE)"| db
    prom -->|"/metrics (Bearer METRICS_AUTH_TOKEN)"| be1
    prom -->|"/metrics (Bearer METRICS_AUTH_TOKEN)"| be2
    graf -->|"PromQL queries"| prom
```

---

## 3. C4 Level 3 — Modular Monolith Component Boundaries

All 9 Django apps enforce strict service-layer encapsulation: HTTP views are thin validators/serializers delegating to `services.py` and `selectors.py`, running cross-module writes inside a single `transaction.atomic()` unit.

```mermaid
flowchart TD
    api["DRF API Gateway (/api/v1/*)<br/>TraceIdMiddleware + SimpleJWT + SecurityHeadersMiddleware"]

    subgraph core["Core Domain Modules"]
        sales["sales<br/>Customers, SalesOrders, IdempotencyRecord"]
        proc["procurement<br/>Suppliers, Requisitions (SoD), POs, GoodsReceipts"]
        mfg["manufacturing<br/>Versioned BOMs, DFS Cycle Guard, WorkOrders, Production"]
        inv["inventory<br/>Warehouses, Products, StockBalance, InventoryTransaction Ledger"]
        fin["finance<br/>COA, AccountingPeriods, Double-Entry GL, Invoices, Payments, Reports"]
    end

    subgraph platform["Platform & Governance Modules"]
        acc["accounts<br/>Users, RBAC RolePermission, Cookie Auth, Lockout"]
        aud["audit<br/>Append-only AuditLog + Timeline Redaction"]
        rep["reporting<br/>Fixed-Query Dashboard KPIs + Global Search"]
        wf["workflow<br/>Reserved shared workflow state helpers"]
    end

    api --> acc
    api --> sales
    api --> proc
    api --> mfg
    api --> inv
    api --> fin
    api --> rep
    api --> aud

    sales -->|"reserve_stock_batch / issue_reserved_stock_batch"| inv
    sales -->|"post_sales_dispatch_journal"| fin
    proc -->|"receive_stock_into_ledger"| inv
    proc -->|"post_goods_receipt_journal"| fin
    mfg -->|"propose_requisition_for_shortage"| proc
    mfg -->|"reserve_stock_batch / issue_reserved / record_receipt"| inv
    mfg -->|"post_production_journal"| fin
    fin -->|"get_inventory_valuation_totals (reconciliation)"| inv

    sales -->|"record_audit_event"| aud
    proc -->|"record_audit_event"| aud
    mfg -->|"record_audit_event"| aud
    fin -->|"record_audit_event"| aud
    inv -->|"record_audit_event"| aud
    acc -->|"record_audit_event"| aud
```

---

## 4. Entity-Relationship (ER) Overview

Key tables, foreign keys, append-only ledger triggers, and separation-of-duties constraints in PostgreSQL 16:

```mermaid
erDiagram
    User ||--o{ AuditLog : "actor"
    User ||--o{ SalesOrder : "created_by"
    User ||--o{ PurchaseRequisition : "requested_by / reviewed_by (SoD)"
    User ||--o{ PurchaseOrder : "created_by / issued_by (SoD)"
    User ||--o{ JournalEntry : "created_by / posted_by (SoD)"

    Customer ||--o{ SalesOrder : "places"
    SalesOrder ||--|{ SalesOrderLine : "contains"
    SalesOrder ||--o| Invoice : "billed_by (unique)"

    Warehouse ||--o{ StockBalance : "stores"
    Product ||--o{ StockBalance : "tracked_in"
    Warehouse ||--o{ InventoryTransaction : "ledger_wh"
    Product ||--o{ InventoryTransaction : "ledger_sku"

    Supplier ||--o{ PurchaseOrder : "fulfills"
    PurchaseRequisition ||--|{ PurchaseRequisitionLine : "requests"
    PurchaseRequisition ||--o| PurchaseOrder : "converts_to"
    PurchaseOrder ||--|{ PurchaseOrderLine : "orders"
    PurchaseOrder ||--o{ GoodsReceipt : "receives"

    Product ||--o{ BillOfMaterials : "built_from"
    BillOfMaterials ||--|{ BOMLine : "consumes"
    WorkOrder ||--|{ WorkOrderComponent : "locks"
    WorkOrder ||--o{ ProductionRecord : "records"

    AccountingPeriod ||--o{ JournalEntry : "scopes"
    JournalEntry ||--|{ JournalLine : "balances (DR=CR)"
    Account ||--o{ JournalLine : "classifies"
    Invoice ||--o{ CustomerPayment : "settled_by"
```

### Critical Database Guarantees
- **Append-Only Ledgers (`BEFORE UPDATE OR DELETE` Triggers):** `audit_auditlog`, `inventory_inventorytransaction`, posted rows in `finance_journalentry`, and lines belonging to posted entries in `finance_journalline`.
- **Deferred Double-Entry Constraint (`DEFERRABLE INITIALLY DEFERRED`):** `finance_journalentry_balanced` and `finance_journalline_balanced` verify `COUNT(lines) >= 2`, `SUM(debit) > 0`, and `SUM(debit) = SUM(credit)` at commit.
- **Separation of Duties (`CHECK` Constraints):** Enforced in services AND DB (`procurement_req_separation_of_duties`, `procurement_po_separation_of_duties`, `finance_manual_journal_sod`).
- **Non-Negative Stock & Single-Point Bounds:** `inventory_stock_on_hand_non_negative`, `inventory_stock_reserved_non_negative`, `inventory_stock_available_non_negative`, `mfg_wo_never_over_produce`, `finance_invoice_paid_bounds`.
