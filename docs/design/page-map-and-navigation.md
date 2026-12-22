# Page Map and Per-Role Navigation

Aligned to the `220px` dark navy sidebar (`#0F1B2D`) with grouped navigation (`Dashboard`, `SALES`, `OPERATIONS`, `FINANCE`, and `ADMIN` when authorized). Unauthorized groups and links are hidden in the sidebar, and the backend strictly enforces authorization on every endpoint.

---

## 1. Grouped Navigation & Route Map

| Sidebar Group | Sidebar Item | Route(s) & Sub-Views | Primary Roles |
|---|---|---|---|
| *(Top)* | **Dashboard** | `/` | All authenticated roles |
| **SALES** | **Orders** | `/sales/orders`, `/sales/orders/new`, `/sales/orders/:id` (with Order-to-Cash Stepper + Audit Timeline) | `sales` *(own)*, `warehouse`, `finance`, `manager`, `admin` |
| **SALES** | **Customers** | `/sales/customers` (Directory + Create/Edit Drawer) | `sales`, `finance`, `manager`, `admin` |
| **OPERATIONS** | **Stock** | `/inventory/stock` (Tabs: **Balances & Valuation**, **Products**, **Warehouses**, **Ledger**; Receive/Adjust modals) | All operational roles (write: `warehouse`, `manager`, `admin`) |
| **OPERATIONS** | **Requisitions** | `/procurement/requisitions`, `/procurement/requisitions/:id` *(also quick tabs to **Purchase Orders** `/procurement/purchase-orders/:id` & **Suppliers** to keep the sidebar concise)* | `procurement`, `production`, `warehouse`, `finance`, `manager`, `admin` |
| **OPERATIONS** | **Work orders** | `/manufacturing/work-orders`, `/manufacturing/work-orders/:id` *(also tab for **BOMs & Explosion** `/manufacturing/boms`)* | `production`, `warehouse`, `procurement`, `finance`, `manager`, `admin` |
| **FINANCE** | **Invoices** | `/finance/invoices`, `/finance/invoices/:id` (Payments + Record Payment / Void) | `finance`, `manager`, `admin` |
| **FINANCE** | **Journal entries** | `/finance/journals`, `/finance/journals/:id` *(also **Accounting Periods** tab)* | `finance`, `manager`, `admin` |
| **FINANCE** | **Reports** | `/finance/reports` (Trial Balance, Account Ledger, AR Aging, Inventory Valuation) | `finance`, `manager`, `admin` |
| **ADMIN** | **Users & Audit** | `/admin/users` (`manager` read; `admin` write/unlock), `/admin/audit-logs` (`manager`, `admin`) | `manager`, `admin` |
| *(System)* | **Auth / Guard** | `/login` (public), `/access-denied` (`403` fallback) | Public / Authenticated |

*(Design note: Purchase Orders, Suppliers, BOMs, Products, Warehouses, Ledger, and Periods live as contextual tabs/sub-routes inside **Stock**, **Requisitions (Procurement)**, **Work orders (Manufacturing)**, and **Journal entries** so the `220px` sidebar preserves the clean 8-to-10 item density of the reference screenshot without scrolling clutter.)*

---

## 2. Per-Role Sidebar Visibility & Action Matrix

| Navigation Item | `sales` | `warehouse` | `procurement` | `production` | `finance` | `manager` | `admin` |
|---|---|---|---|---|---|---|---|
| **Dashboard** | Sales KPIs + Low Stock | Stock/Dispatch KPIs | PR/PO/Stock KPIs | WO/Stock KPIs | AR/GL/Stock KPIs | All 4 KPIs | All 4 KPIs |
| **SALES -> Orders** | Read/Write *(own)* | Read + **Dispatch** | Hidden | Hidden | Read only | Read/Write/Dispatch | Read/Write/Dispatch |
| **SALES -> Customers** | Read/Write | Hidden | Hidden | Hidden | Read only | Read/Write | Read/Write |
| **OPERATIONS -> Stock** | Read only | Read + **Receive/Adjust** | Read only | Read only | Read only | Read + Write | Read + Write |
| **OPERATIONS -> Requisitions** | Hidden | Requisitions Read + **PO Receive** | Read/Write/Approve*(SoD)*/Convert/PO Issue*(SoD)* | Requisitions Read | Read only | Read/Write/Approve*(SoD)*/Receive | Read/Write/Approve*(SoD)*/Receive |
| **OPERATIONS -> Work orders** | Hidden | Read only | Read only | **Read/Write/Release/Produce/BOMs** | Read only | **Read/Write/Produce/BOMs** | **Read/Write/Produce/BOMs** |
| **FINANCE -> Invoices** | Hidden | Hidden | Hidden | Hidden | **Create/Pay/Void** | **Create/Pay/Void** | Read only |
| **FINANCE -> Journal entries** | Hidden | Hidden | Hidden | Hidden | **Create/Submit/Post*(SoD)*/Reverse/Periods** | **Create/Submit/Post*(SoD)*/Reverse/Periods** | Read only |
| **FINANCE -> Reports** | Hidden | Hidden | Hidden | Hidden | Read all 4 reports | Read all 4 reports | Read all 4 reports |
| **ADMIN -> Users & Audit** | Hidden | Hidden | Hidden | Hidden | Hidden | Users Read + Audit Read | **Users Full/Unlock** + Audit Read |

*(SoD)* = Approval/posting buttons are disabled with an explanatory separation-of-duties notice whenever `record.created_by === currentUser.id` (matching backend enforcement).
