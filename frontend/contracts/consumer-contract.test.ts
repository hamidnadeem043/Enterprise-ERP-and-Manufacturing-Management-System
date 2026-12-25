// @vitest-environment node
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import yaml from "yaml";

interface OpenApiSpec {
  paths: Record<string, Record<string, {
    parameters?: Array<{ name: string; in: string; required?: boolean }>;
    requestBody?: {
      content?: { "application/json"?: { schema?: { $ref?: string } } };
    };
    responses?: Record<string, {
      content?: { "application/json"?: { schema?: { $ref?: string } } };
    }>;
  }>>;
  components: {
    schemas: Record<string, {
      properties?: Record<string, unknown>;
      required?: string[];
    }>;
  };
}

const OPENAPI_PATH = path.resolve(process.cwd(), "../docs/api/openapi.yaml");
const spec = yaml.parse(fs.readFileSync(OPENAPI_PATH, "utf-8")) as OpenApiSpec;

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
  it("declares every endpoint, method, header, request field, and response field consumed by the SPA", () => {
    const consumerContracts: Array<{
      path: string;
      method: "get" | "post" | "patch";
      requiredHeaders?: string[];
      requestFields?: string[];
      successStatus: "200" | "201";
      responseFields?: string[];
    }> = [
      {
        path: "/api/v1/accounts/auth/session/",
        method: "get",
        successStatus: "200",
        responseFields: ["authenticated"],
      },
      {
        path: "/api/v1/accounts/auth/csrf/",
        method: "get",
        successStatus: "200",
        responseFields: ["csrf_token"],
      },
      {
        path: "/api/v1/accounts/auth/login/",
        method: "post",
        requestFields: ["username", "password"],
        successStatus: "200",
        responseFields: ["access", "user"],
      },
      {
        path: "/api/v1/accounts/auth/refresh/",
        method: "post",
        successStatus: "200",
        responseFields: ["access", "user"],
      },
      {
        path: "/api/v1/accounts/auth/logout/",
        method: "post",
        successStatus: "200",
      },
      {
        path: "/api/v1/reporting/dashboard/",
        method: "get",
        successStatus: "200",
        responseFields: [
          "warehouse_label",
          "kpis",
          "pipeline",
          "valuation_by_type",
          "needs_attention",
        ],
      },
      {
        path: "/api/v1/reporting/search/",
        method: "get",
        successStatus: "200",
        responseFields: ["query", "products", "sales_orders", "invoices"],
      },
      {
        path: "/api/v1/sales/orders/",
        method: "post",
        requiredHeaders: ["Idempotency-Key"],
        requestFields: ["customer_id", "warehouse_id", "auto_reserve", "priority", "lines"],
        successStatus: "201",
        responseFields: ["id", "order_number", "status", "priority", "total_amount", "lines"],
      },
      {
        path: "/api/v1/sales/orders/{id}/lifecycle/",
        method: "get",
        successStatus: "200",
        responseFields: ["order_id", "order_number", "status", "stages"],
      },
      {
        path: "/api/v1/inventory/stock/",
        method: "get",
        successStatus: "200",
        responseFields: ["count", "results"],
      },
      {
        path: "/api/v1/procurement/requisitions/{id}/approve/",
        method: "post",
        successStatus: "200",
        responseFields: ["id", "requisition_number", "status"],
      },
      {
        path: "/api/v1/procurement/purchase-orders/{id}/receive/",
        method: "post",
        requiredHeaders: ["Idempotency-Key"],
        requestFields: ["lines"],
        successStatus: "201",
      },
      {
        path: "/api/v1/manufacturing/boms/",
        method: "post",
        requestFields: ["product_id", "activate", "lines"],
        successStatus: "201",
        responseFields: ["id", "product_sku", "version", "is_active", "lines"],
      },
      {
        path: "/api/v1/manufacturing/work-orders/{id}/produce/",
        method: "post",
        requiredHeaders: ["Idempotency-Key"],
        requestFields: ["quantity_produced"],
        successStatus: "201",
        responseFields: ["id", "work_order_number", "quantity_produced"],
      },
      {
        path: "/api/v1/finance/invoices/",
        method: "post",
        requiredHeaders: ["Idempotency-Key"],
        requestFields: ["sales_order_id"],
        successStatus: "201",
        responseFields: ["id", "invoice_number", "status", "total_amount", "balance_due"],
      },
      {
        path: "/api/v1/finance/payments/",
        method: "post",
        requiredHeaders: ["Idempotency-Key"],
        requestFields: ["invoice_id", "amount"],
        successStatus: "201",
        responseFields: ["id", "payment_number", "amount"],
      },
      {
        path: "/api/v1/finance/journal-entries/{id}/post/",
        method: "post",
        successStatus: "200",
        responseFields: ["id", "entry_number", "status", "lines"],
      },
    ];

    for (const item of consumerContracts) {
      const pathEntry = spec.paths[item.path];
      expect(pathEntry, `Missing OpenAPI path ${item.path}`).toBeDefined();
      const op = pathEntry![item.method];
      expect(op, `Missing ${item.method.toUpperCase()} ${item.path}`).toBeDefined();

      if (item.requiredHeaders) {
        const declaredHeaders = (op!.parameters ?? [])
          .filter((p) => p.in === "header" && p.required)
          .map((p) => p.name);
        for (const hdr of item.requiredHeaders) {
          expect(declaredHeaders, `${item.path} missing required header ${hdr}`).toContain(hdr);
        }
      }

      if (item.requestFields) {
        const reqSchema = resolveSchema(op!.requestBody?.content?.["application/json"]?.schema);
        expect(reqSchema).toBeTruthy();
        for (const field of item.requestFields) {
          expect(
            reqSchema!.properties,
            `${item.path} missing request field ${field}`
          ).toHaveProperty(field);
        }
      }

      if (item.responseFields) {
        const respSchema = resolveSchema(
          op!.responses?.[item.successStatus]?.content?.["application/json"]?.schema
        );
        expect(respSchema).toBeTruthy();
        for (const field of item.responseFields) {
          expect(
            respSchema!.properties,
            `${item.path} missing response field ${field}`
          ).toHaveProperty(field);
        }
      }
    }
  });
});
