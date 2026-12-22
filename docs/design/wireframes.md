# Low-Fidelity Wireframes (Six Key Screens)

Baseline visual geometry across every authenticated screen:
- Fixed `220px` dark navy sidebar (`#0F1B2D`, `#1D3557` active pill tint)
- White top bar (`#FFFFFF`, `1px #E1E5EB` bottom border) with labelled `Search` input on left and initials avatar + Name + Role on right (plus flat Theme/Locale controls)
- Flat `#F6F7F9` canvas with `24px` padding, navy `#1F3864` page heading, muted `#5B6676` subtitle, `#FFFFFF` `8px`-radius `1px #E1E5EB` bordered panels, zero shadows on cards, and real synthetic furniture-factory seed data (`WH-MAIN`, `OAK-PLANK-8FT`, `OAK-DINING-CHAIR`, `Nordic Living Retailers`).

---

## Screen 1: Login (`/login`)

```text
+-----------------------------------------------------------------------------------+
|                                                               [Theme] [EN | UR]   |
|                                                                                   |
|                        +-----------------------------------+                      |
|                        |  APEX ERP                         |                      |
|                        |  Manufacturing & Finance Suite    |                      |
|                        |-----------------------------------|                      |
|                        |  [AlertCircle if 401/429 error]   |                      |
|                        |  Invalid credentials.             |                      |
|                        |  Trace ID: 9f0500dd75bd4892       |                      |
|                        |                                   |                      |
|                        |  Username *                       |                      |
|                        |  [_____________________________]  |                      |
|                        |                                   |                      |
|                        |  Password *                       |                      |
|                        |  [_______________________] [Eye]  |                      |
|                        |                                   |                      |
|                        |  [        Sign In (#1D4E89)    ]  |                      |
|                        |                                   |                      |
|                        |  Access token kept in memory.     |                      |
|                        |  Refresh cookie: HttpOnly/Strict. |                      |
|                        +-----------------------------------+                      |
+-----------------------------------------------------------------------------------+
```

**States:** Inline Zod validation errors; loading spinner on submit; lockout/throttle `TraceErrorBanner` with copyable `trace_id`.

---

## Screen 2: Operational Dashboard (`/`)

Matches the approved reference screenshot closely while incorporating accessible icon+text badges, role-based filtering, and a second focused chart (`Inventory valuation by category`) below the top panels:

```text
+-----------------+-----------------------------------------------------------------+
| Apex ERP        | Search [Orders, SKUs, invoices_______]   [Theme] [EN] (HN) Hamid  |
| [Dashboard*]    |                                                       Manager   |
|                 +-----------------------------------------------------------------+
| SALES           | Dashboard (#1F3864)                                             |
|   Orders        | Main Timber Yard (WH-MAIN) · synthetic demo data                |
|   Customers     |                                                                 |
|                 | +---------------+ +-----------------+ +-----------+ +---------+ |
| OPERATIONS      | | Open sales    | | Below reorder   | | Pending   | | Receiv- | |
|   Stock         | | orders        | | level (#FEF3C7) | | approvals | | ables   | |
|   Requisitions  | | 12            | | 3 items #92400E | | 2 (#1D4E) | |$48,230  | |
|   Work orders   | | 5 reserved... | | Oak planks...   | | Waiting...| |$6,120...| |
|                 | +---------------+ +-----------------+ +-----------+ +---------+ |
| FINANCE         |                                                                 |
|   Invoices      | +---------------------------+ +-------------------------------+ |
|   Journal ent.  | | Order-to-cash pipeline    | | Needs attention               | |
|   Reports       | | Reserved    [====    ]  5 | | Document        Issue  Status | |
|                 | | In prod.    [==      ]  3 | | PR-20261214-A41C Oak.. [i Aw.]| |
| ADMIN           | | Dispatched  [===     ]  4 | | SO-20261214-2E9D Nord. [v Rdy]| |
|   Users & Audit | | Invoiced    [======= ]  9 | | WO-0007          Brass [! Sh.]| |
|                 | +---------------------------+ | INV-2026-000004  34d.. [! Ovd]| |
|                 |                               +-------------------------------+ |
|                 | +-------------------------------------------------------------+ |
|                 | | Inventory Valuation by Category (Recharts Bar)              | |
|                 | | Raw Material $2,658.00 | Components $255.00 | FG $1,610.00  | |
|                 | +-------------------------------------------------------------+ |
+-----------------+-----------------------------------------------------------------+
```

**Notes:** `Order-to-cash pipeline` uses `#1D4E89` bars (`Reserved`, `In production`, `Dispatched`) and `#0F8B8D` teal (`Invoiced`). `Needs attention` badges include `14px` Lucide icon + text (`[Clock Awaiting approval]`, `[CheckCircle2 Ready to dispatch]`, `[AlertTriangle Shortage]`, `[AlertCircle Overdue]`) and clean responsive sizing with no inner scrollbar clipping.

---

## Screen 3: Sales Order Detail with Order-to-Cash Stepper (`/sales/orders/:id`)

```text
+-----------------+-----------------------------------------------------------------+
| [220px Sidebar] | Search [Orders, SKUs, invoices_______]             (HN) Hamid   |
+-----------------+-----------------------------------------------------------------+
|                 | Sales > Orders > SO-20261215-2E9D41E7                           |
|                 |                                                                 |
|                 | SO-20261215-2E9D41E7  [CheckCircle2 Reserved] [Cancel][Dispatch]|
|                 | Nordic Living Retailers · Main Timber Yard (WH-MAIN) · USD      |
|                 |                                                                 |
|                 | +-------------------------------------------------------------+ |
|                 | | ORDER-TO-CASH PROGRESS                                      | |
|                 | | [v] Reserved ---> (*) Procurement ---> ( ) Production       | |
|                 | |     10:14 UTC         PR-004 Approved      WO-009 Planned   | |
|                 | |                 ---> ( ) Dispatched   ---> ( ) Invoiced       | |
|                 | +-------------------------------------------------------------+ |
|                 |                                                                 |
|                 | [ Order Lines ]  [ Activity Timeline ]                          |
|                 | +-----------------------------------------+ +-----------------+ |
|                 | | SKU              | Qty    | Price |Total| | Totals          | |
|                 | |------------------+--------+-------+-----| | Subtotal $399.90| |
|                 | | OAK-DINING-CHAIR | 2.0000 |199.95 |399.9| | Total    $399.90| |
|                 | +-----------------------------------------+ +-----------------+ |
+-----------------+-----------------------------------------------------------------+
```

---

## Screen 4: Stock List (`/inventory/stock`)

```text
+-----------------+-----------------------------------------------------------------+
| [220px Sidebar] | Search [Orders, SKUs, invoices_______]             (HN) Hamid   |
+-----------------+-----------------------------------------------------------------+
|                 | Stock Balances & Valuation         [+ Receipt] [Adjust] [CSV]   |
|                 | Main Timber Yard (WH-MAIN) · Moving weighted-average cost       |
|                 |                                                                 |
|                 | [Balances] [Products] [Warehouses] [Inventory Ledger]           |
|                 |                                                                 |
|                 | [Filter SKU/Name____] [WH: WH-MAIN v] [Low stock only] [Cols v] |
|                 | +-------------------------------------------------------------+ |
|                 | | SKU              | Product      | On Hand | Reserved |  Value | |
|                 | |------------------+--------------+---------+----------+--------| |
|                 | | OAK-PLANK-8FT    | White Oak..  | 60.0000 |  12.0000 |1470.00 | |
|                 | | BRASS-SCREW-BOX  | Brass Screws | 30.0000 |   0.0000 | 255.00 | |
|                 | | WALNUT-VENEER    | Walnut Veneer|  8.0000 |   0.0000 | 336.00 | |
|                 | |                  | [! Below Reorder]                     | |
|                 | +-------------------------------------------------------------+ |
+-----------------+-----------------------------------------------------------------+
```

---

## Screen 5: Requisition Approval (`/procurement/requisitions/:id`)

```text
+-----------------+-----------------------------------------------------------------+
| [220px Sidebar] | Search [Orders, SKUs, invoices_______]             (HN) Hamid   |
+-----------------+-----------------------------------------------------------------+
|                 | Operations > Requisitions > PR-20261214-A41C                    |
|                 |                                                                 |
|                 | PR-20261214-A41C  [Clock Awaiting approval] [Reject] [Approve*] |
|                 | Requester: proc_lead · Warehouse: WH-MAIN                       |
|                 |                                                                 |
|                 | +-------------------------------------------------------------+ |
|                 | | [ShieldAlert] Separation of Duties: Requesters cannot       | |
|                 | | approve their own requisition. (Shown if self-viewing)        | |
|                 | +-------------------------------------------------------------+ |
|                 |                                                                 |
|                 | +-------------------------------------------------------------+ |
|                 | | SKU              | Product           | Qty     | Est. Cost  | |
|                 | |------------------+-------------------+---------+------------| |
|                 | | OAK-PLANK-8FT    | White Oak Plank   | 10.0000 |    $24.5000| |
|                 | +-------------------------------------------------------------+ |
|                 | | Audit History: created -> submitted -> waiting manager        | |
|                 | +-------------------------------------------------------------+ |
+-----------------+-----------------------------------------------------------------+
```

---

## Screen 6: Invoice Detail with Payments (`/finance/invoices/:id`)

```text
+-----------------+-----------------------------------------------------------------+
| [220px Sidebar] | Search [Orders, SKUs, invoices_______]             (HN) Hamid   |
+-----------------+-----------------------------------------------------------------+
|                 | Finance > Invoices > INV-2026-000004                          |
|                 |                                                                 |
|                 | INV-2026-000004  [AlertCircle Overdue]   [Void*] [+ Payment]    |
|                 | Order: SO-20261214-2E9D41E7 · Nordic Living Retailers · GL ->   |
|                 |                                                                 |
|                 | +---------------------------------------+ +-------------------+ |
|                 | | Invoice Lines                         | | Summary           | |
|                 | | OAK-DINING-TABLE | 10.00 | $649.50  | | Subtotal $6,495.00| |
|                 | +---------------------------------------+ | Tax         $0.00 | |
|                 |                                         | Paid      $375.00 | |
|                 | +---------------------------------------+ | Balance  $6,120.00| |
|                 | | Recorded Payments                     | +-------------------+ |
|                 | | PAY-2026-000001 | 2026-12-01 | $375.00|                     |
|                 | +---------------------------------------+                     |
+-----------------+-----------------------------------------------------------------+
```
