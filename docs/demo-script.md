# Final Capstone Live Demo Script (Order-to-Cash & Live Failover Recovery)

Use this step-by-step script for a live 10-minute presentation/examiner walkthrough against `http://localhost:8080`.

---

## 0. Clean Stack Bootstrap

```powershell
# 1. Start PostgreSQL, dual backend replicas, frontend proxy, Prometheus & Grafana
docker compose up -d --build --wait

# 2. Apply migrations & seed synthetic furniture factory + dev role users
docker compose exec -T backend python manage.py migrate
docker compose exec -T backend python manage.py create_initial_admin
docker compose exec -T backend python manage.py seed_demo_data
docker compose exec -T backend python manage.py seed_dev_users
```

---

## Part A: End-to-End Order-to-Cash UI Walkthrough (Multi-Role RBAC)

1. **Sales (`dev_sales`) — Order Creation, Oversell Prevention & Stock Reservation**
   - Sign in as `dev_sales` on `http://localhost:8080/login`.
   - Open **Orders -> New sales order**, select `CUST-NORDIC`, warehouse `WH-MAIN`, SKU `OAK-DINING-CHAIR`.
   - **Negative Proof:** Enter `9999` and click **Create & reserve order** -> observe clean JSON error banner (`insufficient_stock`) with `trace_id`.
   - Change quantity to `2`, set optional priority `expedited`, submit -> lands on `SO-...` detail showing the **Order-to-Cash Lifecycle Stepper** (`Reserved`).

2. **Procurement (`dev_procurement`) — Requisition Creation & Separation of Duties**
   - Sign out and sign in as `dev_procurement`.
   - Open **Requisitions -> New requisition**, select `WH-MAIN`, `OAK-PLANK-8FT`, quantity `10`, submit **Draft -> Submit for approval**.
   - **SoD Proof:** Point out the warning badge *"Separation of duties: requester cannot approve"* — **Approve** is blocked both in UI and backend (`403`).

3. **Manager (`dev_manager`) — Requisition Approval & Draft PO Creation**
   - Sign in as `dev_manager`, open the submitted PR, click **Approve**, choose supplier `SUP-TIMBER`, click **Convert to PO**.
   - **SoD Proof:** Manager created the PO from conversion, so Manager sees *"Separation of duties: creator cannot issue"*.

4. **Procurement (`dev_procurement`) — Issue PO**
   - Sign in as `dev_procurement`, open **Purchase Orders**, select the `draft` PO, click **Issue PO**.

5. **Warehouse (`dev_warehouse`) — Goods Receipt & Stock Capitalization**
   - Sign in as `dev_warehouse`, open **Purchase Orders**, select the `issued` PO, click **Receive goods -> Confirm receipt**.
   - Open **Stock** -> verify `OAK-PLANK-8FT` increased by `+10` and `1200 Raw Material Inventory` / `2000 GRNI` posted automatically.

6. **Production (`dev_production`) — BOM Explosion, Release & Production Recording**
   - Sign in as `dev_production`, open **Work orders -> New work order**, select `OAK-DINING-CHAIR`, `WH-MAIN`, quantity `2`, click **Create work order**.
   - Click **Release & reserve materials** (locks component rows atomically).
   - Click **Record production -> Review & record -> Record production** -> finished chairs `+2` added to `WH-MAIN`.

7. **Warehouse (`dev_warehouse`) — Dispatch Sales Order**
   - Sign in as `dev_warehouse`, open the `SO-...` order, click **Dispatch order -> Confirm dispatch**. Stock reserved/on-hand decrement by `2` and COGS journal entry posts automatically.

8. **Finance (`dev_finance`) — Invoicing, Full Payment & GL Verification**
   - Sign in as `dev_finance`, open **Invoices -> Create invoice**, select the `dispatched` order -> **Review & post invoice -> Create & post invoice**.
   - Click **Record payment** for the full balance due -> balance becomes `$0.00` (`paid`).
   - Open **Reports**:
     - **Trial Balance:** Status badge **`Balanced`** (`Total Debit == Total Credit`).
     - **Inventory Tie-Out:** Status badge **`Reconciled to the cent`** (`Variance == $0.00`).
     - **AR Aging:** Total AR back to `$0.00`.

---

## Part B: Live "Stop One Service" Fault-Tolerance & Recovery Demonstration

```powershell
# 1. Start background traffic & simulate stopping one backend replica
docker compose stop backend

# Immediately reload Dashboard in browser (http://localhost:8080):
# Nginx (erp_backend upstream) routes seamlessly to backend-replica with ZERO errors.

# 2. Restore primary replica and verify Prometheus + Docker health recover automatically
docker compose start backend
docker compose ps
```

Or run the full automated chaos suite (`5` fault scenarios including DB stop -> `503 database_unavailable` -> self-heal, plus `SIGKILL` idempotent replay):
```powershell
.\backend\.venv\Scripts\python.exe scripts\chaos\run_chaos_suite.py
```
