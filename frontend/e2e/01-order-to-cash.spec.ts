import { expect, test, type Page } from "@playwright/test";

const USERS = {
  sales: { username: "dev_sales", password: process.env.E2E_SALES_PASS || "" },
  procurement: { username: "dev_procurement", password: process.env.E2E_PROCUREMENT_PASS || "" },
  manager: { username: "dev_manager", password: process.env.E2E_MANAGER_PASS || "" },
  warehouse: { username: "dev_warehouse", password: process.env.E2E_WAREHOUSE_PASS || "" },
  production: { username: "dev_production", password: process.env.E2E_PRODUCTION_PASS || "" },
  finance: { username: "dev_finance", password: process.env.E2E_FINANCE_PASS || "" },
};

async function confirmDialog(page: Page, confirmName: RegExp | string) {
  const dlg = page.getByRole("dialog").last();
  await expect(dlg).toBeVisible();
  await dlg.getByRole("button", { name: confirmName }).click();
  await expect(dlg).toBeHidden({ timeout: 15_000 });
}

async function selectOptionContaining(page: Page, selector: string, needle: string) {
  const option = page.locator(`${selector} option`, { hasText: needle }).first();
  await expect(option).toBeAttached({ timeout: 15_000 });
  const label = (await option.textContent()) ?? "";
  await page.locator(selector).selectOption({ label });
}

async function waitForLoaded(page: Page) {
  await page.waitForFunction(
    () => document.querySelectorAll('[aria-busy="true"]').length === 0,
    null,
    { timeout: 15_000 }
  );
  await page.waitForTimeout(150);
}

async function loginAs(page: Page, role: keyof typeof USERS) {
  const creds = USERS[role];
  expect(creds.password, `Missing password env var for ${role}`).toBeTruthy();
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: /Apex Timber & Furniture ERP/i })).toBeVisible();
  await page.getByLabel(/Username/i).fill(creds.username);
  await page.getByLabel(/Password/i).fill(creds.password);
  await page.getByRole("button", { name: /^Sign in$/i }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Dashboard/i })).toBeVisible();
  await waitForLoaded(page);
}

async function logout(page: Page) {
  await page.getByRole("button", { name: /user menu/i }).click();
  await page.getByRole("menuitem", { name: /Sign out/i }).click();
  await expect(page).toHaveURL(/\/login$/);
}

async function apiLoginToken(baseURL: string, role: keyof typeof USERS): Promise<string> {
  const creds = USERS[role];
  const resp = await fetch(`${baseURL}/api/v1/accounts/auth/login/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: creds.username, password: creds.password }),
  });
  expect(resp.status).toBe(200);
  const body = (await resp.json()) as { access: string };
  return body.access;
}

async function apiGetJson<T>(baseURL: string, token: string, apiPath: string): Promise<T> {
  const resp = await fetch(`${baseURL}${apiPath}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(resp.status, `GET ${apiPath} status`).toBe(200);
  return (await resp.json()) as T;
}

interface StockBalanceRow {
  product_sku: string;
  quantity_on_hand: string;
  quantity_reserved: string;
  quantity_available: string;
}

async function getStockMap(baseURL: string, token: string) {
  const data = await apiGetJson<{ results: StockBalanceRow[] }>(
    baseURL,
    token,
    "/api/v1/inventory/stock/?page_size=100"
  );
  return new Map(data.results.map((r) => [r.product_sku, r]));
}

test.describe("Full Order-to-Cash Flow, Multi-Role Logins, Negative Paths & Accounting Invariants", () => {
  test("executes customer order -> shortage requisition -> SoD approval -> PO receipt -> BOM production -> dispatch -> invoice -> payment -> closed period rejection", async ({
    page,
    baseURL,
  }) => {
    const resolvedBase = baseURL || "http://localhost:8080";
    const managerToken = await apiLoginToken(resolvedBase, "manager");
    const stockBefore = await getStockMap(resolvedBase, managerToken);
    const chairBefore = stockBefore.get("OAK-DINING-CHAIR");
    const plankBefore = stockBefore.get("OAK-PLANK-8FT");
    expect(chairBefore).toBeDefined();
    expect(plankBefore).toBeDefined();

    // -------------------------------------------------------------------------
    // 1. SALES ROLE: Oversell rejected (negative) -> Valid Sales Order reserved
    // -------------------------------------------------------------------------
    await loginAs(page, "sales");
    await page.getByRole("link", { name: /^Orders$/i }).click();
    await expect(page.getByRole("heading", { level: 1, name: /Sales Orders/i })).toBeVisible();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /New sales order/i }).first().click();
    await selectOptionContaining(page, "#so-customer", "CUST-NORDIC");
    await selectOptionContaining(page, "#so-warehouse", "WH-MAIN");
    await selectOptionContaining(page, "#so-line-prod-0", "OAK-DINING-CHAIR");

    // Negative path: attempt oversell -> rejected cleanly & stock unchanged
    await page.locator("#so-line-qty-0").fill("9999");
    await page.getByRole("button", { name: /Create & reserve order/i }).click();
    await expect(page.getByRole("alert").filter({ hasText: /insufficient_stock/i })).toBeVisible();

    const stockAfterOversell = await getStockMap(resolvedBase, managerToken);
    expect(stockAfterOversell.get("OAK-DINING-CHAIR")?.quantity_reserved).toBe(
      chairBefore!.quantity_reserved
    );

    // Valid order: reserve 2 Solid Oak Dining Chairs
    await page.locator("#so-line-qty-0").fill("2");
    await page.locator("#so-notes").fill("E2E full order-to-cash batch");
    await page.getByRole("button", { name: /Create & reserve order/i }).click();
    await expect(page).toHaveURL(/\/sales\/orders\/[0-9a-f-]+/i);
    await waitForLoaded(page);

    const soHeading = await page.getByRole("heading", { level: 1 }).textContent();
    const soNumber = (soHeading || "").trim();
    expect(soNumber).toMatch(/^SO-/);
    await expect(page.getByText("Reserved", { exact: true }).first()).toBeVisible();

    const stockAfterReserve = await getStockMap(resolvedBase, managerToken);
    expect(Number(stockAfterReserve.get("OAK-DINING-CHAIR")?.quantity_reserved)).toBeCloseTo(
      Number(chairBefore!.quantity_reserved) + 2,
      3
    );
    await logout(page);

    // -------------------------------------------------------------------------
    // 2. PROCUREMENT ROLE: Create Requisition, Submit, verify SoD blocks self-approve
    // -------------------------------------------------------------------------
    await loginAs(page, "procurement");
    await page.getByRole("link", { name: /Requisitions/i }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: /Procurement & Approvals/i })
    ).toBeVisible();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /New requisition/i }).first().click();
    await selectOptionContaining(page, "#req-wh", "WH-MAIN");
    await selectOptionContaining(page, "#req-prod", "OAK-PLANK-8FT");
    await page.locator("#req-qty").fill("10");
    await page.locator("#req-reason").fill(`E2E replenishment for ${soNumber}`);
    await page.getByRole("button", { name: /Create draft requisition/i }).click();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /Submit for approval/i }).click();
    await waitForLoaded(page);

    // Negative path: separation of duties blocks requester from approving their own PR
    await expect(page.getByText(/Separation of duties: requester cannot approve/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /^Approve$/i })).toHaveCount(0);
    await logout(page);

    // -------------------------------------------------------------------------
    // 3. MANAGER ROLE: Approve Requisition -> Convert to PO -> Issue PO
    // -------------------------------------------------------------------------
    await loginAs(page, "manager");
    await page.getByRole("link", { name: /Requisitions/i }).click();
    await waitForLoaded(page);
    await page.locator("tbody tr", { hasText: `E2E replenishment for ${soNumber}` }).first().click();

    await page.getByRole("button", { name: /^Approve$/i }).click();
    await confirmDialog(page, /Approve requisition/i);
    await waitForLoaded(page);

    await selectOptionContaining(page, "#convert-supplier", "SUP-TIMBER");
    await page.getByRole("button", { name: /Convert to PO/i }).click();
    await waitForLoaded(page);

    const poHeading = await page.locator("h2", { hasText: /PO-/ }).first().textContent();
    const poNumber = (poHeading || "").match(/PO-[A-Z0-9-]+/i)?.[0];
    expect(poNumber).toBeTruthy();

    // Negative path: creator of the PO cannot issue their own PO (separation of duties)
    await expect(page.getByText(/Separation of duties: creator cannot issue/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /^Issue PO$/i })).toHaveCount(0);
    await logout(page);

    // -------------------------------------------------------------------------
    // 3b. PROCUREMENT ROLE: Issue Draft PO (independent user from PO creator)
    // -------------------------------------------------------------------------
    await loginAs(page, "procurement");
    await page.getByRole("link", { name: /Requisitions/i }).click();
    await waitForLoaded(page);
    await page.getByRole("tab", { name: /Purchase Orders/i }).click();
    await waitForLoaded(page);
    await page.locator("tbody tr", { hasText: poNumber! }).first().click();

    await page.getByRole("button", { name: /Issue PO/i }).first().click();
    await confirmDialog(page, /^Issue PO$/i);
    await waitForLoaded(page);
    await logout(page);

    // -------------------------------------------------------------------------
    // 4. WAREHOUSE ROLE: Record Goods Receipt on Issued PO -> verifies stock +10
    // -------------------------------------------------------------------------
    await loginAs(page, "warehouse");
    await page.getByRole("link", { name: /Requisitions/i }).click();
    await waitForLoaded(page);
    await page.getByRole("tab", { name: /Purchase Orders/i }).click();
    await waitForLoaded(page);
    await page.locator("tbody tr", { hasText: poNumber! }).first().click();

    await page.getByRole("button", { name: /Receive goods/i }).click();
    await confirmDialog(page, /Confirm receipt/i);
    await waitForLoaded(page);

    const stockAfterReceipt = await getStockMap(resolvedBase, managerToken);
    expect(Number(stockAfterReceipt.get("OAK-PLANK-8FT")?.quantity_on_hand)).toBeCloseTo(
      Number(plankBefore!.quantity_on_hand) + 10,
      3
    );
    await logout(page);

    // -------------------------------------------------------------------------
    // 5. PRODUCTION ROLE: Plan Work Order -> Release -> Record Production (2 chairs)
    // -------------------------------------------------------------------------
    await loginAs(page, "production");
    await page.getByRole("link", { name: /Work orders/i }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: /Work Orders & BOMs/i })
    ).toBeVisible();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /New work order/i }).first().click();
    await selectOptionContaining(page, "#wo-prod", "OAK-DINING-CHAIR");
    await selectOptionContaining(page, "#wo-wh", "WH-MAIN");
    await page.locator("#wo-qty").fill("2");
    await page.locator("#wo-notes").fill(`E2E batch for ${soNumber}`);
    await page.getByRole("button", { name: /Create work order/i }).click();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /Release & reserve materials/i }).click();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /Record production/i }).click();
    await page.getByRole("button", { name: /Review & record/i }).click();
    await confirmDialog(page, /^Record production$/i);
    await waitForLoaded(page);

    const stockAfterProduction = await getStockMap(resolvedBase, managerToken);
    expect(Number(stockAfterProduction.get("OAK-DINING-CHAIR")?.quantity_on_hand)).toBeCloseTo(
      Number(chairBefore!.quantity_on_hand) + 2,
      3
    );
    await logout(page);

    // -------------------------------------------------------------------------
    // 6. WAREHOUSE ROLE: Dispatch Sales Order -> stock on-hand & reserved drop by 2
    // -------------------------------------------------------------------------
    await loginAs(page, "warehouse");
    await page.getByRole("link", { name: /^Orders$/i }).click();
    await waitForLoaded(page);
    await page.locator("tbody tr", { hasText: soNumber }).first().click();
    await expect(page.getByRole("heading", { level: 1, name: soNumber })).toBeVisible();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /Dispatch order/i }).click();
    await confirmDialog(page, /Confirm dispatch/i);
    await waitForLoaded(page);
    await expect(page.getByText(/dispatched/i).first()).toBeVisible();

    const stockAfterDispatch = await getStockMap(resolvedBase, managerToken);
    expect(Number(stockAfterDispatch.get("OAK-DINING-CHAIR")?.quantity_on_hand)).toBeCloseTo(
      Number(chairBefore!.quantity_on_hand),
      3
    );
    expect(Number(stockAfterDispatch.get("OAK-DINING-CHAIR")?.quantity_reserved)).toBeCloseTo(
      Number(chairBefore!.quantity_reserved),
      3
    );
    await logout(page);

    // -------------------------------------------------------------------------
    // 7. FINANCE ROLE: Create Invoice -> Record Full Payment -> Check Invariants -> Closed Period Rejection
    // -------------------------------------------------------------------------
    await loginAs(page, "finance");
    await page.getByRole("link", { name: /^Invoices$/i }).click();
    await waitForLoaded(page);

    await page.getByRole("button", { name: /Create invoice/i }).first().click();
    await selectOptionContaining(page, "#inv-so", soNumber);
    await page.getByRole("button", { name: /Review & post invoice/i }).click();
    await confirmDialog(page, /Create & post invoice/i);
    await waitForLoaded(page);

    // Record full payment against newly created invoice
    await page.getByRole("button", { name: /Record payment/i }).click();
    await page.locator("#pay-ref").fill(`WIRE-${soNumber}`);
    await page.getByRole("button", { name: /Review & post payment/i }).click();
    await confirmDialog(page, /^Post payment$/i);
    await waitForLoaded(page);
    await expect(page.getByText("$0.00").first()).toBeVisible();

    // Verify Financial Reports UI + Backend GL / AR / Inventory Valuation invariants
    await page.getByRole("link", { name: /^Reports$/i }).click();
    await waitForLoaded(page);
    await expect(page.getByText(/^Balanced$/i)).toBeVisible();
    await page.getByRole("tab", { name: /Inventory Tie-Out/i }).click();
    await waitForLoaded(page);
    await expect(page.getByText(/Reconciled to the cent/i)).toBeVisible();

    const financeToken = await apiLoginToken(resolvedBase, "finance");
    const trialBalance = await apiGetJson<{
      grand_total_debit: string;
      grand_total_credit: string;
      is_balanced: boolean;
    }>(resolvedBase, financeToken, "/api/v1/finance/reports/trial-balance/");
    expect(trialBalance.is_balanced).toBe(true);
    expect(trialBalance.grand_total_debit).toBe(trialBalance.grand_total_credit);

    const arAging = await apiGetJson<{ total_ar: string }>(
      resolvedBase,
      financeToken,
      "/api/v1/finance/reports/ar-aging/"
    );
    expect(Number(arAging.total_ar)).toBe(0);

    const invVal = await apiGetJson<{
      subledger_total_value: string;
      gl_total_inventory_balance: string;
      variance: string;
      is_reconciled: boolean;
    }>(resolvedBase, financeToken, "/api/v1/finance/reports/inventory-valuation/");
    expect(invVal.is_reconciled).toBe(true);
    expect(Number(invVal.variance)).toBe(0);
    expect(Number(invVal.subledger_total_value)).toBeCloseTo(
      Number(invVal.gl_total_inventory_balance),
      2
    );

    // Negative path: Close accounting period -> manual journal posting fails cleanly -> Reopen period
    await page.getByRole("link", { name: /Journal entries/i }).click();
    await waitForLoaded(page);
    await page.getByRole("tab", { name: /Accounting Periods/i }).click();
    await waitForLoaded(page);
    await page.getByRole("button", { name: /Close period/i }).first().click();
    await confirmDialog(page, /^Close period$/i);
    await waitForLoaded(page);

    await page.getByRole("button", { name: /New manual journal/i }).click();
    await page.locator("#je-desc").fill("Should fail inside closed period");
    await page.locator("#je-dr").selectOption({ index: 1 });
    await page.locator("#je-cr").selectOption({ index: 2 });
    await page.locator("#je-amt").fill("50.00");
    await page.getByRole("button", { name: /Create draft journal/i }).click();
    await expect(
      page.getByRole("alert").filter({ hasText: /closed|no open accounting period/i })
    ).toBeVisible();
    await page.getByRole("button", { name: /^Cancel$/i }).click();

    // Restore open period for clean post-test state
    await page.getByRole("button", { name: /Reopen period/i }).first().click();
    await confirmDialog(page, /^Reopen period$/i);
    await waitForLoaded(page);
    await logout(page);
  });
});
