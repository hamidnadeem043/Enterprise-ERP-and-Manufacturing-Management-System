# Page Map and Per-Role Navigation

All routes below live behind the authenticated `AppShell` except `/login` (public) and `/access-denied`. Navigation links are filtered cleanly by the user's `role`, while the backend always remains the authoritative security boundary.

---

## 1. Complete Application Page Map

| Group | Route | Screen | Primary Roles |
|---|---|---|---|
| Auth | `/login` | Sign-In Screen (Argon2 + lockout error handling) | Public |
| Overview | `/` | Operational Dashboard (KPIs, focused charts, Needs Attention grid) | All authenticated roles |
| **Sales** | `/sales/orders` | Sales Orders List (status filter, search, CSV export, New Order) | `sales`, `warehouse`, `finance`, `manager`, `admin` |
| **Sales** | `/sales/orders/new` | Create Sales Order Form (with auto-generated `Idempotency-Key`) | `sales`, `manager`, `admin` |
| **Sales** | `/sales/orders/:id` | Sales Order Detail + Order-to-Cash Stepper + Audit Timeline | `sales` (own only), `warehouse`, `finance`, `manager`, `admin` |
| **Sales** | `/sales/customers` | Customers Directory + Create/Edit Customer Drawer | `sales`, `finance`, `manager`, `admin` |
| **Inventory** | `/inventory/stock` | Stock Balances & Moving-Average Valuation List + Adjust/Receive | All operational roles (write: `warehouse`, `manager`, `admin`) |
| **Inventory** | `/inventory/products` | Product Catalog (SKU, type, unit cost, price, reorder level) | All operational roles (write: `warehouse`, `manager`, `admin`) |
| **Inventory** | `/inventory/transactions` | Append-Only Inventory Ledger (`InventoryTransaction`) | All operational roles |
| **Inventory** | `/inventory/warehouses` | Warehouses Directory | All operational roles (write: `warehouse`, `manager`, `admin`) |
| **Procurement** | `/procurement/requisitions` | Purchase Requisitions List + Approval Queue Filter | `procurement`, `production`, `warehouse`, `finance`, `manager`, `admin` |
| **Procurement** | `/procurement/requisitions/:id` | Requisition Detail (Submit / Approve / Reject / Convert to PO + SoD guard) | Same (`approve`/`reject`/`convert`: `procurement`, `manager`, `admin`) |
| **Procurement** | `/procurement/purchase-orders` | Purchase Orders List + Receive Modal | `procurement`, `warehouse`, `finance`, `manager`, `admin` |
| **Procurement** | `/procurement/purchase-orders/:id` | Purchase Order Detail + Partial/Full Goods Receipt (`Idempotency-Key`) | Same (`receive`: `warehouse`, `manager`, `admin`) |
| **Procurement** | `/procurement/suppliers` | Suppliers Directory | `procurement`, `warehouse`, `finance`, `manager`, `admin` |
| **Manufacturing** | `/manufacturing/work-orders` | Work Orders List + Shortage Alert | `production`, `warehouse`, `procurement`, `finance`, `manager`, `admin` |
| **Manufacturing** | `/manufacturing/work-orders/:id` | Work Order Detail (Release, Partial/Full Produce, Complete, Cancel) | Same (write: `production`, `manager`, `admin`) |
| **Manufacturing** | `/manufacturing/boms` | Versioned Bills of Materials + Multi-Level Explosion Preview | `production`, `warehouse`, `procurement`, `finance`, `manager`, `admin` |
| **Finance** | `/finance/invoices` | Customer Invoices List | `finance`, `manager`, `admin` (write: `finance`, `manager`) |
| **Finance** | `/finance/invoices/:id` | Invoice Detail + Payments List + Record Payment / Void Modal | `finance`, `manager`, `admin` |
| **Finance** | `/finance/journals` | General Ledger Journal Entries + Draft/Submit/Post SoD + Reverse | `finance`, `manager`, `admin` |
| **Finance** | `/finance/periods` | Accounting Periods (Open / Close / Reopen) | `finance`, `manager`, `admin` |
| **Finance** | `/finance/reports` | Financial Reports Hub (Trial Balance, Account Ledger, AR Aging, Inventory Valuation) | `finance`, `manager`, `admin` |
| **Admin** | `/admin/users` | User Directory, Create User, Role/Active Toggle, Unlock Lockout | `manager` (read), `admin` (full) |
| **Admin** | `/admin/audit-logs` | System-Wide Append-Only Audit Log Explorer | `manager`, `admin` |
| System | `/access-denied` | Explicit `403` Access Denied Fallback Page | Authenticated |

---

## 2. Per-Role Sidebar Navigation & Capability Matrix

Each role sees **only** the sidebar groups and action buttons permitted by the backend:

| Sidebar Item | `sales` | `warehouse` | `procurement` | `production` | `finance` | `manager` | `admin` |
|---|---|---|---|---|---|---|---|
| **Dashboard** (`/`) | View (Sales KPIs) | View (Stock/Ship KPIs) | View (PO/PR KPIs) | View (WO/Stock KPIs) | View (AR/GL KPIs) | View (All KPIs) | View (All KPIs) |
| **Sales -> Orders** | Read/Write *(own)* | Read + **Dispatch** | Hidden | Hidden | Read only | Read/Write/Dispatch | Read/Write/Dispatch |
| **Sales -> Customers** | Read/Write | Hidden | Hidden | Hidden | Read only | Read/Write | Read/Write |
| **Inventory -> Stock** | Read only | Read + **Receive/Adjust** | Read only | Read only | Read only | Read + Write | Read + Write |
| **Inventory -> Products & Ledger** | Read only | Read + Write | Read only | Read only | Read only | Read + Write | Read + Write |
| **Procurement -> Requisitions** | Hidden | Read only | Read/Write + Approve*(SoD)* | Read only | Read only | Read/Write + Approve*(SoD)* | Read/Write + Approve*(SoD)* |
| **Procurement -> Purchase Orders** | Hidden | Read + **Receive** | Read + Write/Issue*(SoD)* | Hidden | Read only | Read + Write/Issue/Receive | Read + Write/Issue/Receive |
| **Procurement -> Suppliers** | Hidden | Read only | Read/Write | Hidden | Read only | Read/Write | Read/Write |
| **Manufacturing -> Work Orders** | Hidden | Read only | Read only | **Read/Write/Produce** | Read only | **Read/Write/Produce** | **Read/Write/Produce** |
| **Manufacturing -> BOMs** | Hidden | Read only | Read only | **Read/Write/Activate** | Read only | **Read/Write/Activate** | **Read/Write/Activate** |
| **Finance -> Invoices & Payments** | Hidden | Hidden | Hidden | Hidden | **Read/Write** | **Read/Write** | Read only |
| **Finance -> Journals & Periods** | Hidden | Hidden | Hidden | Hidden | **Read/Write/Submit/Post*(SoD)*** | **Read/Write/Submit/Post*(SoD)*** | Read only |
| **Finance -> Reports** | Hidden | Hidden | Hidden | Hidden | Read | Read | Read |
| **Admin -> Users** | Hidden | Hidden | Hidden | Hidden | Hidden | Read only | **Read/Write/Unlock** |
| **Admin -> Audit Logs** | Hidden | Hidden | Hidden | Hidden | Hidden | Read | Read |

*(SoD)* = UI explicitly disables approval/posting actions when `document.created_by === currentUser.id` and shows a tooltip explaining separation of duties (the backend enforces it unconditionally via service guards and PostgreSQL constraints).
