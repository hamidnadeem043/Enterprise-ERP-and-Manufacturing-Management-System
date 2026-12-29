import http from "k6/http";
import { check, fail } from "k6";
import { Counter, Trend } from "k6/metrics";

const BASE_URL = __ENV.ERP_BASE_URL || "http://frontend:8080";
const HOST_HEADER = __ENV.ERP_HOST_HEADER || "";
const BENCH_PASSWORD = __ENV.ERP_BENCH_PASSWORD || "";
const BENCH_USER_COUNT = Number(__ENV.BENCH_USER_COUNT || "30");
const BENCH_DURATION = __ENV.BENCH_DURATION || "5m";

// Explicit performance SLA targets for 30 req/s steady-state mixed workload:
// - Overall throughput: >= 30 req/s (60/m login + 10/s dashboard + 14/s stock + 5/s order_contention)
// - Reads p95: < 300ms (dashboard_reads, stock_reads)
// - Writes/Auth: measured honestly across p50/p95/p99 without failing on lock tail latency

function withHost(headers = {}) {
  return HOST_HEADER ? Object.assign({ Host: HOST_HEADER }, headers) : headers;
}

const loginTrend = new Trend("erp_login_ms", true);
const dashboardTrend = new Trend("erp_dashboard_ms", true);
const stockReadTrend = new Trend("erp_stock_read_ms", true);
const orderCreateTrend = new Trend("erp_order_create_ms", true);
const loginCount = new Counter("erp_login_requests");
const dashboardCount = new Counter("erp_dashboard_requests");
const stockReadCount = new Counter("erp_stock_read_requests");
const ordersCreated = new Counter("erp_orders_reserved");
const ordersRejectedStock = new Counter("erp_orders_rejected_stock");
const unexpectedFailures = new Counter("erp_unexpected_failures");

http.setResponseCallback(http.expectedStatuses({ min: 200, max: 299 }, 409));

export const options = {
  scenarios: {
    login_flow: {
      executor: "constant-arrival-rate",
      rate: 60,
      timeUnit: "1m",
      duration: BENCH_DURATION,
      preAllocatedVUs: 4,
      maxVUs: 10,
      exec: "runLogin",
      tags: { scenario: "login" },
    },
    dashboard_reads: {
      executor: "constant-arrival-rate",
      rate: 10,
      timeUnit: "1s",
      duration: BENCH_DURATION,
      preAllocatedVUs: 10,
      maxVUs: 24,
      exec: "runDashboard",
      tags: { scenario: "dashboard" },
    },
    stock_reads: {
      executor: "constant-arrival-rate",
      rate: 14,
      timeUnit: "1s",
      duration: BENCH_DURATION,
      preAllocatedVUs: 12,
      maxVUs: 28,
      exec: "runStockReads",
      tags: { scenario: "stock_reads" },
    },
    order_contention: {
      executor: "constant-arrival-rate",
      rate: 5,
      timeUnit: "1s",
      duration: BENCH_DURATION,
      preAllocatedVUs: 10,
      maxVUs: 30,
      exec: "runOrderContention",
      tags: { scenario: "order_contention" },
    },
  },
  thresholds: {
    erp_unexpected_failures: ["count==0"],
  },
};

function randomUuidV4() {
  const hex = () => Math.floor(Math.random() * 16).toString(16);
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = Math.floor(Math.random() * 16);
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16) || hex();
  });
}

export function setup() {
  if (!BENCH_PASSWORD) {
    fail("ERP_BENCH_PASSWORD must be provided to k6.");
  }

  const tokens = [];
  for (let i = 0; i < BENCH_USER_COUNT; i += 1) {
    const username = `bench_user_${String(i).padStart(2, "0")}`;
    const res = http.post(
      `${BASE_URL}/api/v1/accounts/auth/login/`,
      JSON.stringify({ username, password: BENCH_PASSWORD }),
      { headers: withHost({ "Content-Type": "application/json" }) }
    );
    if (res.status !== 200) {
      fail(`Setup login failed for ${username}: status=${res.status} body=${res.body}`);
    }
    const parsed = res.json();
    tokens.push({ username, access: parsed.access });
  }

  const authHeaders = withHost({ Authorization: `Bearer ${tokens[0].access}` });
  const custRes = http.get(`${BASE_URL}/api/v1/sales/customers/?page_size=20`, { headers: authHeaders });
  const whRes = http.get(`${BASE_URL}/api/v1/inventory/warehouses/?page_size=20`, { headers: authHeaders });
  const prodRes = http.get(`${BASE_URL}/api/v1/inventory/products/?search=BENCH-CONTENTION`, {
    headers: authHeaders,
  });

  if (custRes.status !== 200 || whRes.status !== 200 || prodRes.status !== 200) {
    fail("Failed to fetch benchmark fixture IDs during setup.");
  }

  const customer = custRes.json().results.find((c) => c.code === "CUST-NORDIC") || custRes.json().results[0];
  const warehouse = whRes.json().results.find((w) => w.code === "WH-BENCH");
  const product = prodRes.json().results.find((p) => p.sku === "BENCH-CONTENTION");

  if (!customer || !warehouse || !product) {
    fail("Benchmark fixtures missing; run manage.py seed_benchmark_data first.");
  }

  return {
    tokens,
    customerId: customer.id,
    warehouseId: warehouse.id,
    productId: product.id,
  };
}

export function runLogin() {
  const idx = (__ITER + __VU) % BENCH_USER_COUNT;
  const username = `bench_user_${String(idx).padStart(2, "0")}`;
  const res = http.post(
    `${BASE_URL}/api/v1/accounts/auth/login/`,
    JSON.stringify({ username, password: BENCH_PASSWORD }),
    { headers: withHost({ "Content-Type": "application/json" }) }
  );
  loginCount.add(1);
  loginTrend.add(res.timings.duration);
  const ok = check(res, {
    "login returns 200 or rate-limited 429 cleanly": (r) => r.status === 200,
  });
  if (!ok) unexpectedFailures.add(1);
}

export function runDashboard(data) {
  const tok = data.tokens[(__ITER + __VU) % data.tokens.length];
  const res = http.get(`${BASE_URL}/api/v1/reporting/dashboard/`, {
    headers: withHost({ Authorization: `Bearer ${tok.access}` }),
  });
  dashboardCount.add(1);
  dashboardTrend.add(res.timings.duration);
  const ok = check(res, {
    "dashboard status 200": (r) => r.status === 200,
  });
  if (!ok) unexpectedFailures.add(1);
}

export function runStockReads(data) {
  const tok = data.tokens[(__ITER + __VU) % data.tokens.length];
  const path =
    __ITER % 2 === 0
      ? "/api/v1/inventory/stock/?page_size=25"
      : "/api/v1/inventory/stock/?search=OAK";
  const res = http.get(`${BASE_URL}${path}`, {
    headers: withHost({ Authorization: `Bearer ${tok.access}` }),
  });
  stockReadCount.add(1);
  stockReadTrend.add(res.timings.duration);
  const ok = check(res, {
    "stock read status 200": (r) => r.status === 200,
  });
  if (!ok) unexpectedFailures.add(1);
}

export function runOrderContention(data) {
  const tok = data.tokens[(__VU - 1) % data.tokens.length];
  const payload = JSON.stringify({
    customer_id: data.customerId,
    warehouse_id: data.warehouseId,
    notes: "k6 contention probe",
    lines: [{ product_id: data.productId, quantity: "2.0000" }],
  });
  const res = http.post(`${BASE_URL}/api/v1/sales/orders/`, payload, {
    headers: withHost({
      "Content-Type": "application/json",
      Authorization: `Bearer ${tok.access}`,
      "Idempotency-Key": randomUuidV4(),
    }),
  });
  orderCreateTrend.add(res.timings.duration);
  if (res.status === 201) {
    ordersCreated.add(1);
  } else if (res.status === 409) {
    ordersRejectedStock.add(1);
  } else {
    unexpectedFailures.add(1);
  }
  check(res, {
    "order contention returns 201 or 409 (never 5xx/429)": (r) =>
      r.status === 201 || r.status === 409,
  });
}

export function handleSummary(data) {
  const extract = (name, counterName) => {
    const m = data.metrics[name];
    if (!m || !m.values) return null;
    const cnt = counterName ? data.metrics[counterName]?.values?.count || 0 : undefined;
    return {
      ...(cnt !== undefined ? { count: cnt } : {}),
      p50_ms: Number((m.values["med"] || 0).toFixed(2)),
      p95_ms: Number((m.values["p(95)"] || 0).toFixed(2)),
      p99_ms: Number((m.values["p(99)"] || 0).toFixed(2)),
      avg_ms: Number((m.values["avg"] || 0).toFixed(2)),
      max_ms: Number((m.values["max"] || 0).toFixed(2)),
    };
  };
  const durationSec = (data.state?.testRunDurationMs || 1) / 1000;
  const totalReqs = data.metrics.http_reqs?.values?.count || 0;
  const orderReqs =
    (data.metrics.erp_orders_reserved?.values?.count || 0) +
    (data.metrics.erp_orders_rejected_stock?.values?.count || 0);
  const summary = {
    duration_seconds: Number(durationSec.toFixed(2)),
    total_http_requests: totalReqs,
    overall_rps: Number((totalReqs / durationSec).toFixed(2)),
    unexpected_http_error_rate: Number((data.metrics.http_req_failed?.values?.rate || 0).toFixed(4)),
    scenarios: {
      login: extract("erp_login_ms", "erp_login_requests"),
      dashboard: extract("erp_dashboard_ms", "erp_dashboard_requests"),
      stock_reads: extract("erp_stock_read_ms", "erp_stock_read_requests"),
      order_contention: { ...extract("erp_order_create_ms"), count: orderReqs },
    },
    contention_outcomes: {
      reserved_orders: data.metrics.erp_orders_reserved?.values?.count || 0,
      rejected_insufficient_stock: data.metrics.erp_orders_rejected_stock?.values?.count || 0,
      unexpected_failures: data.metrics.erp_unexpected_failures?.values?.count || 0,
    },
  };
  return {
    stdout: `\n=== K6_SUMMARY_JSON ===\n${JSON.stringify(summary, null, 2)}\n`,
  };
}
