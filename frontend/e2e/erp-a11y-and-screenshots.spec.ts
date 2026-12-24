import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SCREENSHOT_DIR = path.resolve(import.meta.dirname, "../../docs/screenshots");

const ADMIN_USER = process.env.E2E_ADMIN_USER || "";
const ADMIN_PASS = process.env.E2E_ADMIN_PASS || "";
const SALES_USER = process.env.E2E_SALES_USER || "dev_sales";
const SALES_PASS = process.env.E2E_SALES_PASS || "";
const SAVE_SCREENSHOTS = process.env.E2E_SAVE_SCREENSHOTS === "1";

async function assertNoAxeViolations(page: Page, contextLabel: string) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations, `Axe violations on ${contextLabel}`).toEqual([]);
}

async function waitForLoaded(page: Page) {
  await page.waitForFunction(
    () => document.querySelectorAll('[aria-busy="true"]').length === 0,
    null,
    { timeout: 15_000 }
  );
  // Let CSS transitions and Recharts SVG frames settle.
  await page.waitForTimeout(250);
}

async function ensureLightOrDark(page: Page, wantDark: boolean) {
  const isDark = await page.evaluate(() =>
    document.documentElement.classList.contains("dark")
  );
  if (isDark !== wantDark) {
    const toggleBtn = page.getByRole("button", { name: /Toggle light or dark theme/i });
    if ((await toggleBtn.count()) > 0) {
      await toggleBtn.click();
    } else {
      await page.evaluate((dark) => {
        document.documentElement.classList.toggle("dark", dark);
      }, wantDark);
    }
    await page.waitForTimeout(200);
  }
}

async function snap(page: Page, filename: string) {
  if (!SAVE_SCREENSHOTS) return;
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, filename), fullPage: false });
}

test.describe("Enterprise ERP UI: Security, A11y (Light & Dark), RTL & Screenshots", () => {
  test("verifies all pages with axe-core (color-contrast), RTL layout, silent refresh, and RBAC", async ({
    page,
  }) => {
    expect(ADMIN_USER, "E2E_ADMIN_USER must be provided").toBeTruthy();
    expect(ADMIN_PASS, "E2E_ADMIN_PASS must be provided").toBeTruthy();
    expect(SALES_PASS, "E2E_SALES_PASS must be provided").toBeTruthy();

    const consoleErrors: string[] = [];
    page.on("pageerror", (err) => consoleErrors.push(`pageerror: ${err.message}`));
    page.on("console", (msg) => {
      if (msg.type() === "error" && !msg.text().includes("401")) {
        consoleErrors.push(`console.error: ${msg.text()}`);
      }
    });

    // 1. Login page: Light & Dark a11y + screenshots
    await page.goto("/login");
    await expect(page.getByRole("heading", { name: /Apex Timber & Furniture ERP/i })).toBeVisible();
    await waitForLoaded(page);
    await assertNoAxeViolations(page, "login-light");
    await snap(page, "login-light.png");

    await ensureLightOrDark(page, true);
    await assertNoAxeViolations(page, "login-dark");
    await snap(page, "login-dark.png");
    await ensureLightOrDark(page, false);

    // 2. Sign in as admin (real form + memory-only token check)
    await page.getByLabel(/Username/i).fill(ADMIN_USER);
    await page.getByLabel(/Password/i).fill(ADMIN_PASS);
    await page.getByRole("button", { name: /^Sign in$/i }).click();

    await expect(page.getByRole("heading", { level: 1, name: /Dashboard/i })).toBeVisible();
    await waitForLoaded(page);

    // Security check: access token must NOT be persisted in Web Storage
    const storageCounts = await page.evaluate(() => ({
      ls: window.localStorage.length,
      ss: window.sessionStorage.length,
    }));
    expect(storageCounts.ls).toBe(0);
    expect(storageCounts.ss).toBe(0);

    // Silent refresh check: hard reload keeps user authenticated via HttpOnly cookie
    await page.reload();
    await expect(page.getByRole("heading", { level: 1, name: /Dashboard/i })).toBeVisible();
    await waitForLoaded(page);

    // Seed an end-to-end sample Sales Order if none exists yet so Order Detail has real data
    await page.goto("/sales/orders");
    await waitForLoaded(page);
    const hasExistingOrder = (await page.locator("tbody tr").count()) > 0;
    if (!hasExistingOrder) {
      await page.getByRole("button", { name: /New sales order/i }).first().click();
      await page.locator("#so-customer").selectOption({ index: 1 });
      await page.locator("#so-warehouse").selectOption({ index: 1 });
      // Pick first finished good or any product with available stock
      const productOptions = await page.locator("#so-line-prod-0 option").allTextContents();
      const oakTableIdx = productOptions.findIndex((t) => t.includes("OAK-TABLE"));
      await page
        .locator("#so-line-prod-0")
        .selectOption({ index: oakTableIdx > 0 ? oakTableIdx : 1 });
      await page.locator("#so-line-qty-0").fill("1");
      await page.getByRole("button", { name: /Create & reserve order/i }).click();
      await expect(page).toHaveURL(/\/sales\/orders\/[0-9a-f-]+/i);
      await waitForLoaded(page);
    }

    // Grab first sales order ID for detail route
    await page.goto("/sales/orders");
    await waitForLoaded(page);
    await page.locator("tbody tr").first().click();
    await expect(page).toHaveURL(/\/sales\/orders\/[0-9a-f-]+/i);
    await waitForLoaded(page);
    const detailPath = new URL(page.url()).pathname;

    // Seed a requisition too if requisitions table is empty so Procurement screenshot is rich
    await page.goto("/procurement/requisitions");
    await waitForLoaded(page);
    if ((await page.locator("tbody tr").count()) === 0) {
      await page.getByRole("button", { name: /New requisition/i }).first().click();
      await page.locator("#req-wh").selectOption({ index: 1 });
      await page.locator("#req-prod").selectOption({ index: 1 });
      await page.locator("#req-qty").fill("25");
      await page.locator("#req-reason").fill("Replenish safety stock for oak dining tables");
      await page.getByRole("button", { name: /Create draft requisition/i }).click();
      await waitForLoaded(page);
      await page.getByRole("button", { name: /Submit for approval/i }).click();
      await waitForLoaded(page);
    }

    // 3. Visit every key route in Light & Dark theme and assert zero axe violations
    const routes: Array<{ slug: string; path: string; heading: RegExp }> = [
      { slug: "dashboard", path: "/", heading: /Dashboard/i },
      { slug: "sales-orders", path: "/sales/orders", heading: /Sales Orders/i },
      { slug: "sales-order-detail", path: detailPath, heading: /SO-/i },
      { slug: "customers", path: "/sales/customers", heading: /Customers/i },
      { slug: "stock", path: "/inventory/stock", heading: /Inventory & Stock/i },
      { slug: "procurement", path: "/procurement/requisitions", heading: /Procurement & Approvals/i },
      { slug: "work-orders", path: "/manufacturing/work-orders", heading: /Work Orders & BOMs/i },
      { slug: "invoices", path: "/finance/invoices", heading: /Invoices & Payments/i },
      { slug: "journals", path: "/finance/journals", heading: /General Ledger & Journals/i },
      { slug: "reports", path: "/finance/reports", heading: /Financial Reports/i },
      { slug: "users-audit", path: "/admin/users", heading: /Users & Security Audit Log/i },
    ];

    for (const r of routes) {
      await page.goto(r.path);
      await expect(page.getByRole("heading", { level: 1, name: r.heading })).toBeVisible();
      await waitForLoaded(page);

      await ensureLightOrDark(page, false);
      await assertNoAxeViolations(page, `${r.slug}-light`);
      await snap(page, `${r.slug}-light.png`);

      await ensureLightOrDark(page, true);
      await assertNoAxeViolations(page, `${r.slug}-dark`);
      await snap(page, `${r.slug}-dark.png`);

      await ensureLightOrDark(page, false);
    }

    // 4. Urdu RTL AppShell proof in real Chromium
    await page.goto("/");
    await waitForLoaded(page);
    await page.getByRole("button", { name: /Switch language/i }).click();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.locator("html")).toHaveAttribute("lang", "ur");
    await assertNoAxeViolations(page, "app-shell-urdu-rtl");
    await snap(page, "app-shell-urdu-rtl.png");
    await page.getByRole("button", { name: /زبان تبدیل کریں/i }).click();
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");

    // 5. Sign out + RBAC negative gate check as Sales user
    await page.getByRole("button", { name: /user menu/i }).click();
    await page.getByRole("menuitem", { name: /Sign out/i }).click();
    await expect(page).toHaveURL(/\/login$/);

    await page.getByLabel(/Username/i).fill(SALES_USER);
    await page.getByLabel(/Password/i).fill(SALES_PASS);
    await page.getByRole("button", { name: /^Sign in$/i }).click();
    await expect(page.getByRole("heading", { level: 1, name: /Dashboard/i })).toBeVisible();
    await expect(page.getByRole("link", { name: /Invoices/i })).toHaveCount(0);

    await page.goto("/finance/invoices");
    await expect(page.getByRole("heading", { level: 1, name: /Access Denied/i })).toBeVisible();
    await assertNoAxeViolations(page, "access-denied-light");
    expect(consoleErrors, "Unexpected console/CSP/page errors").toEqual([]);
  });
});
