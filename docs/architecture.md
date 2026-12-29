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

---

## 5. UML Diagrams & Exported Artifacts

Each UML diagram below is authored in Mermaid and exported as both vector `.svg` and raster `.png` under [docs/diagrams/](diagrams/) via [scripts/generate_uml_diagrams.py](../scripts/generate_uml_diagrams.py).

### 5.1 Class Diagram — Key Domain Model

![UML Domain Class Diagram](diagrams/uml-class-domain.png)

*Vector export:* [uml-class-domain.svg](diagrams/uml-class-domain.svg)

```mermaid
classDiagram
    class User {
        +UUID id
        +str username
        +UserRole role
        +str company_code
        +bool is_active
        +deactivate()
        +reset_lockout()
    }
    class SalesOrder {
        +UUID id
        +str order_number
        +str status
        +str priority
        +Decimal subtotal_amount
        +Decimal total_amount
        +reserve_stock()
        +dispatch_order()
        +cancel_order()
    }
    class SalesOrderLine {
        +UUID id
        +Decimal quantity
        +Decimal unit_price_snapshot
        +str currency
        +line_total()
    }
    class Product {
        +UUID id
        +str sku
        +str product_type
        +Decimal unit_cost
        +Decimal unit_price
        +Decimal reorder_level
    }
    class StockBalance {
        +Decimal quantity_on_hand
        +Decimal quantity_reserved
        +Decimal average_unit_cost
        +Decimal inventory_value
        +reserve_batch()
        +record_receipt()
    }
    class InventoryTransaction {
        +UUID id
        +str transaction_type
        +Decimal quantity_delta
        +Decimal unit_cost
        +Decimal total_cost
    }
    class PurchaseRequisition {
        +UUID id
        +str req_number
        +str status
        +submit()
        +approve()
        +convert_to_po()
    }
    class PurchaseOrder {
        +UUID id
        +str po_number
        +str status
        +issue_po()
        +receive_goods()
    }
    class BillOfMaterials {
        +int version
        +bool is_active
        +validate_no_cycle()
        +explode_requirements()
    }
    class WorkOrder {
        +UUID id
        +str status
        +Decimal planned_quantity
        +Decimal produced_quantity
        +release_and_reserve()
        +record_production()
    }
    class Invoice {
        +UUID id
        +str invoice_number
        +Decimal total_amount
        +Decimal amount_paid
        +create_from_order()
        +void_by_reversal()
    }
    class JournalEntry {
        +UUID id
        +str entry_number
        +str status
        +post_automatic_journal()
        +reverse_entry()
    }
    class JournalLine {
        +int line_number
        +Decimal debit
        +Decimal credit
    }
    class AuditLog {
        +int id
        +str action
        +UUID trace_id
        +JSONB before_values
        +JSONB after_values
    }

    User "1" --> "0..*" SalesOrder : creates
    SalesOrder "1" *-- "1..*" SalesOrderLine : contains
    SalesOrderLine "0..*" --> "1" Product : sku
    Product "1" <-- "0..*" StockBalance : tracks
    StockBalance "1" ..> "1..*" InventoryTransaction : append-only ledger
    User "2" <-- "0..*" PurchaseRequisition : requested/approved SoD
    PurchaseRequisition "1" --> "0..1" PurchaseOrder : converts
    Product "1" --> "0..*" BillOfMaterials : versioned BOM
    BillOfMaterials "1" --> "0..*" WorkOrder : builds
    SalesOrder "1" --> "0..1" Invoice : bills
    Invoice "1" --> "1..*" JournalEntry : posts GL
    JournalEntry "1" *-- "2..*" JournalLine : balanced DR=CR
    JournalEntry "1..*" --> "1..*" AuditLog : audited
```

### 5.2 Sequence Diagram — Sales Order Creation with Idempotency & Deterministic Locking

![UML Sequence Order Creation](diagrams/uml-seq-order-idempotency.png)

*Vector export:* [uml-seq-order-idempotency.svg](diagrams/uml-seq-order-idempotency.svg)

```mermaid
sequenceDiagram
    autonumber
    participant C as Client / React SPA
    participant V as SalesOrderView (DRF + RBAC)
    participant S as sales.services.create_sales_order
    participant I as inventory.services.reserve_stock_batch
    participant DB as PostgreSQL 16

    C->>V: POST /api/v1/sales/orders/ (Idempotency-Key)
    V->>S: validate serializer + company scope
    rect rgb(230, 245, 245)
        Note over S,DB: transaction.atomic() BEGIN
        S->>DB: INSERT sales_idempotencyrecord ON CONFLICT DO NOTHING
        alt Idempotency-Key already exists
            DB-->>S: SELECT sales_idempotencyrecord FOR UPDATE
            alt Same request payload hash
                S-->>C: 201 Created (Replay stored response)
            else Different request payload hash
                S-->>C: 409 Conflict (idempotency_conflict)
            end
        else New key — canonical lock ordering
            S->>I: Sort lines by (product_id, warehouse_id) ASC
            I->>DB: SELECT stockbalance FOR UPDATE ORDER BY (product_id, warehouse_id)
            I->>DB: UPDATE quantity_reserved += qty (CHECK available >= 0)
            I->>DB: INSERT inventory_inventorytransaction (RESERVATION)
            S->>DB: INSERT SalesOrder(RESERVED) + Lines + AuditLog
            S->>DB: UPDATE IdempotencyRecord(201, response_json) + COMMIT
            S-->>C: 201 Created + X-Trace-Id
        end
    end
```

### 5.3 Sequence Diagram — Goods Receipt with Moving-Average Valuation & GL Posting

![UML Sequence Goods Receipt GL](diagrams/uml-seq-receipt-gl.png)

*Vector export:* [uml-seq-receipt-gl.svg](diagrams/uml-seq-receipt-gl.svg)

```mermaid
sequenceDiagram
    autonumber
    participant W as Warehouse User
    participant P as procurement.services.receive_purchase_order
    participant PO as PurchaseOrder / Lines
    participant I as inventory.services.record_receipt
    participant F as finance.services.post_goods_receipt_journal
    participant DB as PostgreSQL 16

    W->>P: POST /api/v1/procurement/purchase-orders/{id}/receive/ (Idempotency-Key)
    rect rgb(230, 245, 245)
        Note over P,DB: Single transaction.atomic() boundary
        P->>PO: SELECT PurchaseOrder & Lines FOR UPDATE
        PO-->>P: Verify duplicate receipt / qty_received + qty <= qty_ordered
        alt Over-receipt attempted
            P-->>W: Rollback + 409 Conflict (OverReceiptError)
        end
        P->>I: record_receipt(qty, po_line.unit_cost_snapshot)
        I->>DB: LOCK StockBalance + compute total_cost & new average_unit_cost
        I->>DB: INSERT InventoryTransaction(RECEIPT, total_cost)
        I->>DB: UPDATE StockBalance(on_hand, inventory_value, avg_unit_cost)
        P->>F: post_goods_receipt_journal(tx.total_cost, receipt_id)
        F->>DB: Check open AccountingPeriod + idempotent source key
        F->>DB: INSERT JournalEntry(POSTED) + DR Raw Inventory / CR GRNI
        P->>DB: UPDATE PO status (PARTIALLY_RECEIVED / RECEIVED) + AuditLog
        Note over DB: DEFERRABLE TRIGGER checks SUM(debit)=SUM(credit) on COMMIT
        P-->>W: 201 Created (Receipt + Balanced GL Entry)
    end
```

### 5.4 Activity Diagram — Requisition Approval to Purchase Order

![UML Activity Requisition to PO](diagrams/uml-activity-req-po.png)

*Vector export:* [uml-activity-req-po.svg](diagrams/uml-activity-req-po.svg)

```mermaid
flowchart TD
    Start((Start)) --> ReqDraft["Requester: Create Requisition (DRAFT)<br/>or propose_requisition_for_shortage()"]
    ReqDraft --> ReqSubmit["Requester: Submit Requisition<br/>status -> SUBMITTED + AuditLog"]
    ReqSubmit --> SoD{"Reviewer != Requester?<br/>(Service + DB CHECK)"}
    SoD -- No --> ErrSelf["Reject: 403 / SelfApprovalForbiddenError"]
    SoD -- Yes --> LockReq["Acquire SELECT ... FOR UPDATE on Requisition"]
    LockReq --> Decision{"Manager Decision?"}
    Decision -- Reject --> Rejected["status -> REJECTED (Terminal) + AuditLog"] --> EndReject((End))
    Decision -- Approve --> Approved["status -> APPROVED + AuditLog"]
    Approved --> ConvertPO["Buyer: Convert to PurchaseOrder<br/>Requisition -> CONVERTED, PO -> DRAFT"]
    ConvertPO --> IssuePO["Buyer: Issue PO<br/>PO -> ISSUED + price snapshot"]
    IssuePO --> ReceivePO["Warehouse: Record Goods Receipts<br/>PARTIALLY_RECEIVED -> RECEIVED + GL"]
    ReceivePO --> EndOK((End))
```

### 5.5 Deployment Diagram — Docker Compose HA Replicas, TLS & Internal DB Network

![UML Deployment Docker Compose Stack](diagrams/uml-deploy-docker-ha-tls.png)

*Vector export:* [uml-deploy-docker-ha-tls.svg](diagrams/uml-deploy-docker-ha-tls.svg)

```mermaid
flowchart TB
    browser["Client Browser<br/>React 18 SPA + In-Memory Access JWT + HttpOnly Refresh Cookie"]

    subgraph docker_host["Docker Compose Internal Bridge Network (erp_internal)"]
        tls["&lt;&lt;container&gt;&gt; tls-proxy (prod-tls profile)<br/>nginx:1.27.3-alpine | 127.0.0.1:8443 TLS 1.2/1.3<br/>Runtime self-signed certs in gitignored infra/tls/certs/"]
        nginx_fe["&lt;&lt;container&gt;&gt; frontend<br/>nginxinc/nginx-unprivileged | :8080<br/>upstream erp_backend (failover max_fails=1 fail_timeout=5s)"]
        be1["&lt;&lt;container&gt;&gt; backend<br/>python:3.12.8-slim (non-root) | Gunicorn 6 workers"]
        be2["&lt;&lt;container&gt;&gt; backend-replica<br/>python:3.12.8-slim (non-root) | Gunicorn 6 workers"]
        pg[("&lt;&lt;database&gt;&gt; db (SPOF)<br/>postgres:16.6-alpine | Internal Only (No Public Port)<br/>erp_app least-priv + Immutability &amp; GL Triggers<br/>Encrypted pg_dump -Fc backups")]
        prom["&lt;&lt;container&gt;&gt; prometheus<br/>prom/prometheus:v3.0.1 | :9090 | Bearer /metrics"]
        graf["&lt;&lt;container&gt;&gt; grafana<br/>grafana-oss:11.4.0 | :3000 | 6-panel ERP Dashboard"]
    end

    browser -->|":8443 HTTPS (prod-tls)"| tls
    browser -->|":8080 HTTP (local dev)"| nginx_fe
    tls --> nginx_fe
    nginx_fe -->|"/api/* & /health"| be1
    nginx_fe -->|"/api/* & /health (failover)"| be2
    be1 -->|"5432/TCP CONN_MAX_AGE=60"| pg
    be2 -->|"5432/TCP CONN_MAX_AGE=60"| pg
    prom -->|"/metrics"| be1
    prom -->|"/metrics"| be2
    graf -->|"PromQL"| prom
```
