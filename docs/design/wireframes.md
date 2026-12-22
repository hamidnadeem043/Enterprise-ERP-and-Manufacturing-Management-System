# Low-Fidelity Wireframes (Six Key Screens)

All wireframes follow the `24px` workspace padding, `4px` spacing grid, left dark rail (`240px`, collapsible to `64px`), and `1px` bordered panels with zero decorative clutter.

---

## Screen 1: Login (`/login`)

```text
+-----------------------------------------------------------------------------------+
|  [ThemeToggle] [EN | UR]                                                          |
|                                                                                   |
|                        +-----------------------------------+                      |
|                        |  [ShieldCheck]  APEX ERP          |                      |
|                        |  Manufacturing & Finance Suite    |                      |
|                        |-----------------------------------|                      |
|                        |  [TraceErrorAlert if 401/429]     |                      |
|                        |  "Invalid credentials."           |                      |
|                        |  trace_id: 9f0500dd...            |                      |
|                        |                                   |                      |
|                        |  Username *                       |                      |
|                        |  [_____________________________]  |                      |
|                        |                                   |                      |
|                        |  Password *                       |                      |
|                        |  [_______________________] [Eye]  |                      |
|                        |                                   |                      |
|                        |  [        Sign In (Primary)    ]  |                      |
|                        |                                   |                      |
|                        |  Access token kept in memory.     |                      |
|                        |  Session secured via HttpOnly     |                      |
|                        |  refresh cookie.                  |                      |
|                        +-----------------------------------+                      |
+-----------------------------------------------------------------------------------+
```

**States:** Loading spinner on button; inline Zod validation error below fields; `429` throttle or `401` lockout error banner with `trace_id`; clean redirect to `/` upon success.

---

## Screen 2: Operational Dashboard (`/`)

```text
+------------------+----------------------------------------------------------------+
|  APEX ERP        | [=] Search orders, SKUs, invoices... [Ctrl+K]  [Bell] [Theme] |
|                  | Home > Dashboard                               [Fin Lead v]   |
|  OVERVIEW        +----------------------------------------------------------------+
|  > Dashboard     | Dashboard                               [+ New Sales Order]    |
|                  |                                                                |
|  SALES           | +---------------+ +---------------+ +-----------+ +----------+ |
|    Orders        | | Open Orders   | | Below Reorder | | Pending   | | Open AR  | |
|    Customers     | |          14   | |           3   | | Approvals | | $4,250.00| |
|  INVENTORY       | | 9 Reserved    | | Needs PO/Prod | |       4   | | 2 Overdue| |
|    Stock         | +---------------+ +---------------+ +-----------+ +----------+ |
|    Products      |                                                                |
|  PROCUREMENT     | +-----------------------------+ +----------------------------+ |
|    Requisitions  | | Sales Order Pipeline        | | Inventory Value Breakdown  | |
|    Purchase Ord. | | [Recharts Horizontal Bar:   | | [Recharts Bar: Raw Mat vs  | |
|  MANUFACTURING   | |  Draft / Reserved / Disp.]  | |  Component vs Finished FG] | |
|    Work Orders   | +-----------------------------+ +----------------------------+ |
|    BOMs          |                                                                |
|  FINANCE         | +------------------------------------------------------------+ |
|    Invoices      | | Needs Attention                          [Filter: All v]   | |
|    Journals      | |------------------------------------------------------------| |
|    Reports       | | Type        | Reference        | Issue           | Action  | |
|                  | | Stock Low   | WALNUT-VENEER-4X8| Avail 8 <= 10   | [Create] | |
|  ADMIN           | | Requisition | PR-20261215-01   | Awaiting Approv.| [Review] | |
|    Users         | | Invoice     | INV-2026-000004  | 18d Past Due    | [Record] | |
|                  | +------------------------------------------------------------+ |
+------------------+----------------------------------------------------------------+
```

**States:** Skeleton KPI cards & table rows while loading; role-filtered KPIs (cards unauthorized for the caller's role are omitted cleanly rather than showing empty `0`); empty "Needs Attention" state with green check icon; `TraceErrorBanner` with retry button on query failure.

---

## Screen 3: Sales Order Detail with Order-to-Cash Stepper (`/sales/orders/:id`)

```text
+------------------+----------------------------------------------------------------+
|  [Sidebar]       | Sales > Orders > SO-20261215-A1B2C3                            |
+------------------+----------------------------------------------------------------+
|  SO-20261215-A1B2C3   [CheckCircle Reserved]                 [Cancel] [Dispatch*] |
|  Customer: CUST-NORDIC (Nordic Living Retailers) | Warehouse: WH-MAIN | USD       |
|-----------------------------------------------------------------------------------|
|  ORDER-TO-CASH PROGRESS                                                           |
|  (✓) Reserved ------> (●) Procurement ---> (○) Production ---> (○) Dispatched     |
|      10:14 UTC            PR-004 Approved      WO-009 In Prog.     Pending        |
|                                                              ---> (○) Invoiced    |
|                                                                   Pending         |
|-----------------------------------------------------------------------------------|
|  [ Order Lines ]   [ Linked Operations ]   [ Audit Timeline ]                     |
|                                                                                   |
|  +----------------------------------------------------------+ +-----------------+ |
|  | SKU               | Qty Ordered | Unit Price | Line Total| | Order Summary   | |
|  |-------------------+-------------+------------+-----------| | Subtotal $399.90| |
|  | OAK-DINING-CHAIR  |      2.0000 |    $199.95 |   $399.90 | | Tax        $0.00| |
|  |                   |             |            |           | | Total    $399.90| |
|  +----------------------------------------------------------+ +-----------------+ |
|                                                                                   |
|  Audit Timeline:                                                                  |
|  • 10:14 UTC  sales_rep  sales.order_created  (RESERVED, total=399.90)            |
+-----------------------------------------------------------------------------------+
```

*`[Dispatch]` renders enabled only when `status == 'reserved'` and role is `warehouse|manager|admin`; clicking opens a `ConfirmDialog` warning that stock will be issued and COGS posted.*

---

## Screen 4: Stock List (`/inventory/stock`)

```text
+------------------+----------------------------------------------------------------+
|  [Sidebar]       | Inventory > Stock Balances                                     |
+------------------+----------------------------------------------------------------+
|  Stock Balances & Valuation       [+ Record Receipt]  [Adjustment]  [Export CSV]  |
|-----------------------------------------------------------------------------------|
|  [Search SKU/Name_______] [Warehouse: All v] [Filter: Below Reorder v] [Saved v] |
|                                                             [Columns v]           |
|-----------------------------------------------------------------------------------|
|  SKU              | Product          | WH      | On Hand | Reserved | Avail | Value|
|  -----------------+------------------+---------+---------+----------+-------+------|
|  BRASS-SCREW-BOX  | Brass Wood Screws| WH-MAIN | 30.0000 |   0.0000 | 30.00 |255.00|
|  WALNUT-VENEER    | Walnut Veneer    | WH-MAIN |  8.0000 |   0.0000 | [!] 8 |336.00|
|  OAK-DINING-CHAIR | Solid Oak Chair  | WH-MAIN |  8.0000 |   2.0000 |  6.00 |680.00|
|-----------------------------------------------------------------------------------|
|  Showing 1-6 of 6                                            [< Prev] [1] [Next >]|
+-----------------------------------------------------------------------------------+
```

**Details:** Numbers use `tabular-nums` and right alignment; `Available <= Reorder` displays `[AlertTriangle Low Stock]` badge; clicking `+ Record Receipt` or `Adjustment` opens a sectioned form modal with required reason notes and confirmation.

---

## Screen 5: Requisition Approval (`/procurement/requisitions/:id`)

```text
+------------------+----------------------------------------------------------------+
|  [Sidebar]       | Procurement > Requisitions > PR-20261215-0012                  |
+------------------+----------------------------------------------------------------+
|  PR-20261215-0012   [Clock Submitted]       [Reject] [Approve*]  [Convert to PO]  |
|  Requester: proc_lead | Warehouse: WH-MAIN | Reason: Shortage for WO-20261215-09  |
|-----------------------------------------------------------------------------------|
|  [WarningBanner if currentUser.id == requisition.requested_by]:                   |
|  "Separation of Duties: As the requester, you cannot approve or reject this PR."  |
|-----------------------------------------------------------------------------------|
|  Requested Lines                                                                  |
|  SKU               | Product                      | Qty Needed | Est. Unit Cost   |
|  ------------------+------------------------------+------------+------------------|
|  OAK-PLANK-8FT     | Kiln-Dried White Oak Plank   |    20.0000 |         $24.5000 |
|                                                                                   |
|  Audit & Approval History                                                         |
|  • 11:02 UTC  proc_lead  procurement.requisition_created    (draft)               |
|  • 11:05 UTC  proc_lead  procurement.requisition_submitted  (submitted)           |
+-----------------------------------------------------------------------------------+
```

*`Approve` / `Reject` open a `ConfirmDialog` (optional/required decision notes) and send the request atomically; upon `approved`, `[Convert to PO]` prompts supplier selection.*

---

## Screen 6: Invoice Detail with Payments (`/finance/invoices/:id`)

```text
+------------------+----------------------------------------------------------------+
|  [Sidebar]       | Finance > Invoices > INV-2026-000001                            |
+------------------+----------------------------------------------------------------+
|  INV-2026-000001   [Clock Partially Paid]           [Void*]  [+ Record Payment]   |
|  Order: SO-20261215-A1B2C3 | Customer: CUST-NORDIC | Due: 2027-01-14 | Journal -> |
|-----------------------------------------------------------------------------------|
|  +------------------------------------------+ +---------------------------------+ |
|  | Invoice Line Items                       | | Balance Summary                 | |
|  | SKU              | Qty    | Price | Total| | Subtotal                $399.90 | |
|  | OAK-DINING-CHAIR | 2.0000 |199.95 |399.90| | Tax (0%)                  $0.00 | |
|  |                                          | | Total                   $399.90 | |
|  +------------------------------------------+ | Paid                    $150.00 | |
|                                               | Balance Due             $249.90 | |
|  +------------------------------------------+ +---------------------------------+ |
|  | Recorded Customer Payments               |                                     |
|  | Payment #       | Date       | Ref | Amt |                                     |
|  | PAY-2026-000001 | 2026-12-15 |W-10 |150.0|                                     |
|  +------------------------------------------+                                     |
+-----------------------------------------------------------------------------------+
```

**Financial Safeguards:** `[Void]` is enabled only when `amount_paid == 0.00` and `status == 'issued'` (prompts reason + explains GL reversal); `[+ Record Payment]` auto-attaches a fresh UUID `Idempotency-Key` per submission attempt, enforces `0.01 <= amount <= balance_due`, and requires confirmation.
