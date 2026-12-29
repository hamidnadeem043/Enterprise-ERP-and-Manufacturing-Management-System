// @vitest-environment node
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import yaml from "yaml";

interface OpenApiSpec {
  paths: Record<
    string,
    Record<
      string,
      {
        parameters?: Array<{ name: string; in: string; required?: boolean }>;
        requestBody?: {
          content?: { "application/json"?: { schema?: { $ref?: string } } };
        };
        responses?: Record<
          string,
          {
            content?: { "application/json"?: { schema?: { $ref?: string; type?: string } } };
          }
        >;
      }
    >
  >;
  components: {
    schemas: Record<
      string,
      {
        properties?: Record<string, unknown>;
        required?: string[];
      }
    >;
  };
}

interface ConsumerContractEntry {
  path: string;
  method: "get" | "post" | "patch";
  requiredHeaders?: string[];
  requestFields?: string[];
  successStatus: "200" | "201";
  responseFields?: string[];
}

const OPENAPI_PATH = path.resolve(process.cwd(), "../docs/api/openapi.yaml");
const FRONTEND_SRC_DIR = path.resolve(process.cwd(), "src");
const spec = yaml.parse(fs.readFileSync(OPENAPI_PATH, "utf-8")) as OpenApiSpec;

const DYNAMIC_ACTION_EXPANSIONS: Record<string, string[]> = {
  "/api/v1/finance/journal-entries/{id}/{action}/": [
    "/api/v1/finance/journal-entries/{id}/submit/",
    "/api/v1/finance/journal-entries/{id}/post/",
    "/api/v1/finance/journal-entries/{id}/reverse/",
  ],
  "/api/v1/finance/periods/{id}/{action}/": [
    "/api/v1/finance/periods/{id}/close/",
    "/api/v1/finance/periods/{id}/reopen/",
  ],
  "/api/v1/manufacturing/work-orders/{id}/{action}/": [
    "/api/v1/manufacturing/work-orders/{id}/release/",
    "/api/v1/manufacturing/work-orders/{id}/complete/",
    "/api/v1/manufacturing/work-orders/{id}/cancel/",
  ],
  "/api/v1/procurement/purchase-orders/{id}/{action}/": [
    "/api/v1/procurement/purchase-orders/{id}/issue/",
    "/api/v1/procurement/purchase-orders/{id}/cancel/",
  ],
  "/api/v1/procurement/requisitions/{id}/{action}/": [
    "/api/v1/procurement/requisitions/{id}/submit/",
    "/api/v1/procurement/requisitions/{id}/approve/",
    "/api/v1/procurement/requisitions/{id}/reject/",
    "/api/v1/procurement/requisitions/{id}/convert/",
  ],
};

function collectClientEndpoints(): Set<string> {
  const results = new Set<string>();

  function walk(dir: string) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (entry.name === "__tests__") continue;
        walk(full);
        continue;
      }
      if (!/\.(ts|tsx)$/.test(entry.name)) continue;
      if (
        entry.name === "schema.d.ts" ||
        entry.name === "testSetup.ts" ||
        entry.name.endsWith(".test.ts") ||
        entry.name.endsWith(".test.tsx")
      ) {
        continue;
      }
      const txt = fs.readFileSync(full, "utf-8");
      const re = /([`"'])(\/api\/v1\/[^`"'\n?#]*)/g;
      for (const match of txt.matchAll(re)) {
        const surroundingBefore = txt.slice(Math.max(0, match.index - 160), match.index);
        if (/AUTH_NO_REFRESH_PATHS\s*=\s*new\s+Set\(\[[^\]]*$/s.test(surroundingBefore)) {
          // Allowlist of paths excluded from silent retry in client.ts (not HTTP call sites)
          continue;
        }
        const prefix = txt.slice(Math.max(0, match.index - 24), match.index);
        if (/includes\($/.test(prefix.trimEnd()) || /paths\[$/.test(prefix.trimEnd())) {
          // Path substrings used in url.includes(...) or TypeScript paths["..."] index types
          continue;
        }
        const rawPath = match[2];
        const ctx = txt.slice(match.index + match[0].length, match.index + match[0].length + 140);
        const methodMatch = ctx.match(/method\s*:\s*["'](GET|POST|PATCH|PUT|DELETE)["']/);
        const method = (methodMatch ? methodMatch[1] : "GET").toLowerCase();

        // Normalize UUID interpolations to {id} and dynamic action suffix to {action}
        const norm = rawPath.replace(/\$\{action\}/g, "{action}").replace(/\$\{[^}]+\}/g, "{id}");
        const baseNorm = norm.split("?")[0];

        if (baseNorm in DYNAMIC_ACTION_EXPANSIONS) {
          for (const expanded of DYNAMIC_ACTION_EXPANSIONS[baseNorm]) {
            results.add(`${method} ${expanded}`);
          }
        } else {
          results.add(`${method} ${baseNorm}`);
        }
      }
    }
  }

  walk(FRONTEND_SRC_DIR);
  return results;
}

const CONSUMER_CONTRACTS: ConsumerContractEntry[] = [
  // Accounts & Session Auth
  { path: "/api/v1/accounts/auth/session/", method: "get", successStatus: "200", responseFields: ["authenticated"] },
  { path: "/api/v1/accounts/auth/csrf/", method: "get", successStatus: "200", responseFields: ["csrf_token"] },
  { path: "/api/v1/accounts/auth/login/", method: "post", requestFields: ["username", "password"], successStatus: "200", responseFields: ["access", "user"] },
  { path: "/api/v1/accounts/auth/refresh/", method: "post", successStatus: "200", responseFields: ["access", "user"] },
  { path: "/api/v1/accounts/auth/logout/", method: "post", successStatus: "200" },
  { path: "/api/v1/accounts/me/", method: "get", successStatus: "200", responseFields: ["id", "username", "role", "company_code"] },
  { path: "/api/v1/accounts/users/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/accounts/users/{id}/", method: "patch", successStatus: "200", responseFields: ["id", "role", "is_active"] },
  { path: "/api/v1/accounts/users/{id}/unlock/", method: "post", successStatus: "200", responseFields: ["id", "username", "is_locked"] },

  // Audit & Reporting
  { path: "/api/v1/audit/logs/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/audit/entity-timeline/", method: "get", successStatus: "200", responseFields: ["results"] },
  {
    path: "/api/v1/reporting/dashboard/",
    method: "get",
    successStatus: "200",
    responseFields: ["warehouse_label", "kpis", "pipeline", "valuation_by_type", "needs_attention"],
  },
  { path: "/api/v1/reporting/search/", method: "get", successStatus: "200", responseFields: ["query", "products", "sales_orders", "invoices"] },

  // Inventory
  { path: "/api/v1/inventory/warehouses/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/inventory/products/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/inventory/stock/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/inventory/transactions/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/inventory/receipts/", method: "post", requestFields: ["product_id", "warehouse_id", "quantity"], successStatus: "201", responseFields: ["transaction", "balance"] },
  { path: "/api/v1/inventory/adjustments/", method: "post", requestFields: ["product_id", "warehouse_id", "quantity_delta", "notes"], successStatus: "201", responseFields: ["transaction", "balance"] },

  // Sales
  { path: "/api/v1/sales/customers/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/sales/customers/", method: "post", requestFields: ["code", "name"], successStatus: "201", responseFields: ["id", "code", "name"] },
  { path: "/api/v1/sales/orders/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/sales/orders/", method: "post", requiredHeaders: ["Idempotency-Key"], requestFields: ["customer_id", "warehouse_id", "auto_reserve", "priority", "lines"], successStatus: "201", responseFields: ["id", "order_number", "status", "priority", "total_amount", "lines"] },
  { path: "/api/v1/sales/orders/{id}/", method: "get", successStatus: "200", responseFields: ["id", "order_number", "status", "priority", "lines"] },
  { path: "/api/v1/sales/orders/{id}/lifecycle/", method: "get", successStatus: "200", responseFields: ["order_id", "order_number", "status", "stages"] },
  { path: "/api/v1/sales/orders/{id}/reserve/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/sales/orders/{id}/dispatch/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/sales/orders/{id}/cancel/", method: "post", successStatus: "200", responseFields: ["id", "status"] },

  // Procurement
  { path: "/api/v1/procurement/suppliers/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/procurement/requisitions/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/procurement/requisitions/", method: "post", requestFields: ["warehouse_id", "reason", "lines"], successStatus: "201", responseFields: ["id", "requisition_number", "status", "lines"] },
  { path: "/api/v1/procurement/requisitions/{id}/submit/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/procurement/requisitions/{id}/approve/", method: "post", successStatus: "200", responseFields: ["id", "requisition_number", "status"] },
  { path: "/api/v1/procurement/requisitions/{id}/reject/", method: "post", requestFields: ["reason"], successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/procurement/requisitions/{id}/convert/", method: "post", requestFields: ["supplier_id"], successStatus: "201", responseFields: ["id", "po_number", "status"] },
  { path: "/api/v1/procurement/purchase-orders/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/procurement/purchase-orders/{id}/issue/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/procurement/purchase-orders/{id}/cancel/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/procurement/purchase-orders/{id}/receive/", method: "post", requiredHeaders: ["Idempotency-Key"], requestFields: ["lines"], successStatus: "201" },

  // Manufacturing
  { path: "/api/v1/manufacturing/boms/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/manufacturing/boms/", method: "post", requestFields: ["product_id", "activate", "lines"], successStatus: "201", responseFields: ["id", "product_sku", "version", "is_active", "lines"] },
  { path: "/api/v1/manufacturing/boms/{id}/activate/", method: "post", successStatus: "200", responseFields: ["id", "is_active"] },
  { path: "/api/v1/manufacturing/work-orders/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/manufacturing/work-orders/", method: "post", requestFields: ["product_id", "warehouse_id", "quantity_planned"], successStatus: "201", responseFields: ["id", "work_order_number", "status", "components"] },
  { path: "/api/v1/manufacturing/work-orders/{id}/release/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/manufacturing/work-orders/{id}/produce/", method: "post", requiredHeaders: ["Idempotency-Key"], requestFields: ["quantity_produced"], successStatus: "201", responseFields: ["id", "work_order_number", "quantity_produced"] },
  { path: "/api/v1/manufacturing/work-orders/{id}/complete/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/manufacturing/work-orders/{id}/cancel/", method: "post", successStatus: "200", responseFields: ["id", "status"] },

  // Finance
  { path: "/api/v1/finance/accounts/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/finance/periods/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/finance/periods/{id}/close/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/finance/periods/{id}/reopen/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/finance/invoices/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/finance/invoices/", method: "post", requiredHeaders: ["Idempotency-Key"], requestFields: ["sales_order_id"], successStatus: "201", responseFields: ["id", "invoice_number", "status", "total_amount", "balance_due"] },
  { path: "/api/v1/finance/invoices/{id}/void/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/finance/payments/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/finance/payments/", method: "post", requiredHeaders: ["Idempotency-Key"], requestFields: ["invoice_id", "amount"], successStatus: "201", responseFields: ["id", "payment_number", "amount"] },
  { path: "/api/v1/finance/journal-entries/", method: "get", successStatus: "200", responseFields: ["count", "results"] },
  { path: "/api/v1/finance/journal-entries/", method: "post", requestFields: ["description", "lines"], successStatus: "201", responseFields: ["id", "entry_number", "status", "lines"] },
  { path: "/api/v1/finance/journal-entries/{id}/submit/", method: "post", successStatus: "200", responseFields: ["id", "status"] },
  { path: "/api/v1/finance/journal-entries/{id}/post/", method: "post", successStatus: "200", responseFields: ["id", "entry_number", "status", "lines"] },
  { path: "/api/v1/finance/journal-entries/{id}/reverse/", method: "post", successStatus: "201", responseFields: ["id", "entry_number", "status"] },
  { path: "/api/v1/finance/reports/trial-balance/", method: "get", successStatus: "200" },
  { path: "/api/v1/finance/reports/account-ledger/", method: "get", successStatus: "200" },
  { path: "/api/v1/finance/reports/ar-aging/", method: "get", successStatus: "200" },
  { path: "/api/v1/finance/reports/inventory-valuation/", method: "get", successStatus: "200" },
];

function resolveSchema(refOrSchema: { $ref?: string } | undefined) {
  if (!refOrSchema?.$ref) return null;
  const prefix = "#/components/schemas/";
  expect(refOrSchema.$ref.startsWith(prefix)).toBe(true);
  const name = refOrSchema.$ref.slice(prefix.length);
  const resolved = spec.components.schemas[name];
  expect(resolved, `Missing OpenAPI schema ${name}`).toBeDefined();
  return resolved;
}

describe("React Consumer <-> OpenAPI Provider Contract", () => {
  it("fails if frontend/src invokes ANY endpoint missing from consumer contract tests", () => {
    const usedByClient = collectClientEndpoints();
    const covered = new Set(CONSUMER_CONTRACTS.map((c) => `${c.method} ${c.path}`));
    const uncovered = [...usedByClient].filter((call) => !covered.has(call));
    expect(uncovered, `Uncovered client API calls detected: ${uncovered.join(", ")}`).toEqual([]);
    expect(usedByClient.size).toBeGreaterThanOrEqual(60);
  });

  it("validates every React client endpoint, method, header, request body, and response schema against openapi.yaml", () => {
    for (const item of CONSUMER_CONTRACTS) {
      const pathEntry = spec.paths[item.path];
      expect(pathEntry, `Missing OpenAPI path ${item.path}`).toBeDefined();
      const op = pathEntry[item.method];
      expect(op, `Missing ${item.method.toUpperCase()} ${item.path}`).toBeDefined();

      if (item.requiredHeaders) {
        const declaredHeaders = (op.parameters ?? [])
          .filter((p) => p.in === "header" && p.required)
          .map((p) => p.name);
        for (const hdr of item.requiredHeaders) {
          expect(declaredHeaders, `${item.path} missing required header ${hdr}`).toContain(hdr);
        }
      }

      if (item.requestFields) {
        const reqSchema = resolveSchema(op.requestBody?.content?.["application/json"]?.schema);
        expect(reqSchema).toBeTruthy();
        for (const field of item.requestFields) {
          expect(
            reqSchema!.properties,
            `${item.method.toUpperCase()} ${item.path} missing request field ${field}`
          ).toHaveProperty(field);
        }
      }

      const okContent = op.responses?.[item.successStatus]?.content?.["application/json"]?.schema;
      expect(okContent, `Missing response schema for ${item.method.toUpperCase()} ${item.path}`).toBeDefined();

      if (item.responseFields) {
        const respSchema = resolveSchema(okContent);
        expect(respSchema).toBeTruthy();
        for (const field of item.responseFields) {
          expect(
            respSchema!.properties,
            `${item.method.toUpperCase()} ${item.path} missing response field ${field}`
          ).toHaveProperty(field);
        }
      }
    }
  });
});
