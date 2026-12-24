import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Navigate, MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "../../auth/AuthContext";
import { clearAccessToken, setAccessToken } from "../../auth/tokenStore";
import { FeedbackProvider } from "../../components/ui/FeedbackContext";
import "../../i18n";
import AccessDeniedPage from "../AccessDeniedPage";
import InvoicesPage from "../InvoicesPage";
import JournalEntriesPage from "../JournalEntriesPage";
import LoginPage from "../LoginPage";
import ProcurementPage from "../ProcurementPage";
import SalesOrderDetailPage from "../SalesOrderDetailPage";
import SalesOrdersPage from "../SalesOrdersPage";
import WorkOrdersPage from "../WorkOrdersPage";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function makeUser(role: string, id = "user-1", username = `dev_${role}`) {
  return {
    id,
    username,
    email: `${username}@apex-erp.local`,
    full_name: `${role} Operator`,
    role,
    company_code: "DEFAULT",
    is_active: true,
    is_locked: false,
    last_login: null,
    created_at: "2026-12-23T00:00:00Z",
  };
}

function AuthGuard({ children }: { children: React.ReactElement }) {
  const { status } = useAuth();
  if (status === "unauthenticated") {
    return <Navigate to="/login" replace />;
  }
  return children;
}

function renderWithAppProviders(
  ui: React.ReactElement,
  { initialRoute = "/", routePath = "*" }: { initialRoute?: string; routePath?: string } = {}
) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <FeedbackProvider>
          <MemoryRouter initialEntries={[initialRoute]}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/access-denied" element={<AccessDeniedPage />} />
              <Route path={routePath} element={<AuthGuard>{ui}</AuthGuard>} />
            </Routes>
          </MemoryRouter>
        </FeedbackProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}

describe("Page-level rules: SoD, confirmations, validation, states, 401/403", () => {
  beforeEach(() => {
    clearAccessToken();
    document.cookie = "csrftoken=test-csrf-tok; path=/";
  });

  afterEach(() => {
    vi.restoreAllMocks();
    clearAccessToken();
  });

  it("renders loading skeleton, trace-ID error banner with retry, and empty state with next action", async () => {
    let calls = 0;
    const user = makeUser("sales");

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/auth/session/")) return jsonResponse({ authenticated: true });
        if (url.includes("/auth/csrf/")) return jsonResponse({ csrf_token: "csrf-1" });
        if (url.includes("/auth/refresh/")) return jsonResponse({ access: "jwt-1", user });
        if (url.includes("/sales/orders/")) {
          calls += 1;
          if (calls === 1) {
            return jsonResponse(
              {
                error: {
                  code: "db_timeout",
                  message: "Order query timed out.",
                  trace_id: "trc-retry-881",
                },
              },
              500
            );
          }
          return jsonResponse({ count: 0, results: [] });
        }
        return jsonResponse({});
      })
    );

    renderWithAppProviders(<SalesOrdersPage />);

    // 1. Loading skeleton appears before data resolves
    expect(document.querySelector('[aria-busy="true"]')).not.toBeNull();

    // 2. Error banner renders message + code + traceId
    await waitFor(() => {
      expect(screen.getByText(/Order query timed out\./i)).toBeInTheDocument();
      expect(screen.getByText(/trc-retry-881/i)).toBeInTheDocument();
    });

    // 3. Clicking Retry refetches and displays EmptyState with action button
    fireEvent.click(screen.getByRole("button", { name: /Retry/i }));
    await waitFor(() => {
      expect(screen.getByText(/No sales orders found/i)).toBeInTheDocument();
    });
    expect(screen.getAllByRole("button", { name: /New sales order/i }).length).toBeGreaterThan(0);
  });

  it("enforces Zod form validation on LoginPage and displays BOM cycle error with trace ID", async () => {
    const user = makeUser("production");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/auth/session/")) return jsonResponse({ authenticated: false });
        return jsonResponse({ error: { code: "not_authenticated", message: "Auth required" } }, 401);
      })
    );

    // Part A: Login form Zod validation
    const { unmount } = renderWithAppProviders(<LoginPage />, {
      initialRoute: "/login",
    });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Sign in$/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /^Sign in$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Username is required\./i)).toBeInTheDocument();
      expect(screen.getByText(/Password is required\./i)).toBeInTheDocument();
    });
    unmount();

    // Part B: BOM creation cycle rejection surfaced clearly
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/auth/session/")) return jsonResponse({ authenticated: true });
        if (url.includes("/auth/refresh/")) return jsonResponse({ access: "jwt-prod", user });
        if (url.includes("/manufacturing/work-orders/")) return jsonResponse({ count: 0, results: [] });
        if (url.includes("/manufacturing/boms/") && (!init?.method || init.method === "GET")) {
          return jsonResponse({ count: 0, results: [] });
        }
        if (url.includes("/inventory/products/")) {
          return jsonResponse({
            count: 1,
            results: [
              {
                id: "prod-oak-chair",
                sku: "OAK-DINING-CHAIR",
                name: "Solid Oak Dining Chair",
                product_type: "finished_good",
                unit_of_measure: "EA",
                unit_cost: "85.0000",
                unit_price: "199.95",
                currency: "USD",
                reorder_level: "5.0000",
                is_active: true,
              },
            ],
          });
        }
        if (url.includes("/manufacturing/boms/") && init?.method === "POST") {
          return jsonResponse(
            {
              error: {
                code: "bom_cycle_detected",
                message: "BOM cycle detected: a product cannot directly contain itself.",
                trace_id: "trc-cycle-404",
              },
            },
            400
          );
        }
        return jsonResponse({});
      })
    );

    renderWithAppProviders(<WorkOrdersPage />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /New BOM version/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /New BOM version/i }));
    await waitFor(() => {
      expect(screen.getAllByRole("option", { name: /OAK-DINING-CHAIR/i }).length).toBe(2);
    });
    fireEvent.change(screen.getByLabelText(/Target finished or subassembly product/i), {
      target: { value: "prod-oak-chair" },
    });
    fireEvent.change(screen.getByLabelText(/Component SKU/i), {
      target: { value: "prod-oak-chair" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create BOM version/i }));

    await waitFor(() => {
      expect(screen.getByText(/bom_cycle_detected/i)).toBeInTheDocument();
      expect(screen.getByText(/trc-cycle-404/i)).toBeInTheDocument();
    });
  });

  it("enforces separation of duties UI states on requisitions and manual journals", async () => {
    const managerSelf = makeUser("manager", "mgr-self-id", "dev_manager");

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/auth/session/")) return jsonResponse({ authenticated: true });
        if (url.includes("/auth/refresh/")) return jsonResponse({ access: "jwt-mgr", user: managerSelf });
        if (url.includes("/procurement/requisitions/")) {
          return jsonResponse({
            count: 2,
            results: [
              {
                id: "req-own",
                requisition_number: "PR-OWN-001",
                warehouse: "wh-1",
                warehouse_code: "WH-MAIN",
                status: "submitted",
                reason: "Own request",
                notes: "",
                requested_by: "mgr-self-id",
                requested_by_username: "dev_manager",
                lines: [],
                created_at: "2026-12-23T10:00:00Z",
              },
              {
                id: "req-other",
                requisition_number: "PR-OTHER-002",
                warehouse: "wh-1",
                warehouse_code: "WH-MAIN",
                status: "submitted",
                reason: "Other request",
                notes: "",
                requested_by: "other-user-id",
                requested_by_username: "dev_procurement",
                lines: [],
                created_at: "2026-12-23T10:05:00Z",
              },
            ],
          });
        }
        if (url.includes("/finance/journal-entries/")) {
          return jsonResponse({
            count: 1,
            results: [
              {
                id: "je-own",
                entry_number: "JE-OWN-001",
                entry_date: "2026-12-23",
                period: "p-1",
                period_name: "2026-12",
                status: "submitted",
                is_manual: true,
                source_type: "finance.ManualJournal",
                description: "Self manual journal",
                currency: "USD",
                reversed_entry: null,
                created_by: "mgr-self-id",
                created_by_username: "dev_manager",
                lines: [],
                created_at: "2026-12-23T10:00:00Z",
              },
            ],
          });
        }
        return jsonResponse({ count: 0, results: [] });
      })
    );

    const { unmount } = renderWithAppProviders(<ProcurementPage />);
    await waitFor(() => {
      expect(screen.getByText("PR-OWN-001")).toBeInTheDocument();
    });

    // Clicking own submitted requisition shows SoD notice and hides Approve button
    fireEvent.click(screen.getByText("PR-OWN-001"));
    await waitFor(() => {
      expect(
        screen.getByText(/Separation of duties: requester cannot approve/i)
      ).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /^Approve$/i })).not.toBeInTheDocument();

    // Clicking someone else's requisition shows Approve button
    fireEvent.click(screen.getByText("PR-OTHER-002"));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Approve$/i })).toBeInTheDocument();
    });
    unmount();

    // Check JournalEntriesPage SoD on submitted manual journal created by caller
    renderWithAppProviders(<JournalEntriesPage />);
    await waitFor(() => {
      expect(screen.getByText("JE-OWN-001")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText("JE-OWN-001"));
    await waitFor(() => {
      expect(
        screen.getByText(/Separation of duties: creator cannot post/i)
      ).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Post entry/i })).not.toBeInTheDocument();
  });

  it("requires explicit ConfirmDialog confirmation before firing financial dispatch and invoice voiding mutations", async () => {
    const manager = makeUser("manager");
    let dispatchCalled = 0;
    let voidCalled = 0;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/auth/session/")) return jsonResponse({ authenticated: true });
        if (url.includes("/auth/refresh/")) return jsonResponse({ access: "jwt-mgr", user: manager });
        if (url.includes("/sales/orders/so-1/dispatch/") && init?.method === "POST") {
          dispatchCalled += 1;
          return jsonResponse({
            id: "so-1",
            order_number: "SO-1",
            status: "dispatched",
            lines: [],
            currency: "USD",
            total_amount: "199.95",
          });
        }
        if (url.includes("/sales/orders/so-1/lifecycle/")) {
          return jsonResponse({ order_id: "so-1", order_number: "SO-1", status: "reserved", stages: [] });
        }
        if (url.includes("/sales/orders/so-1/")) {
          return jsonResponse({
            id: "so-1",
            order_number: "SO-1",
            customer_code: "CUST-1",
            customer_name: "Nordic Living",
            warehouse_code: "WH-MAIN",
            status: "reserved",
            currency: "USD",
            total_amount: "199.95",
            created_by_username: "dev_sales",
            reserved_at: "2026-12-23T10:00:00Z",
            dispatched_at: null,
            lines: [],
          });
        }
        if (url.includes("/finance/invoices/inv-1/void/") && init?.method === "POST") {
          voidCalled += 1;
          return jsonResponse({
            id: "inv-1",
            invoice_number: "INV-1",
            status: "void",
            currency: "USD",
            total_amount: "199.95",
            amount_paid: "0.00",
            balance_due: "0.00",
            lines: [],
          });
        }
        if (url.includes("/finance/invoices/")) {
          return jsonResponse({
            count: 1,
            results: [
              {
                id: "inv-1",
                invoice_number: "INV-1",
                sales_order_number: "SO-1",
                customer_name: "Nordic Living",
                status: "issued",
                currency: "USD",
                issue_date: "2026-12-23",
                due_date: "2027-01-22",
                total_amount: "199.95",
                amount_paid: "0.00",
                balance_due: "199.95",
                lines: [],
              },
            ],
          });
        }
        return jsonResponse({ count: 0, results: [] });
      })
    );

    // 1. Order dispatch confirmation
    const { unmount } = renderWithAppProviders(<SalesOrderDetailPage />, {
      initialRoute: "/sales/orders/so-1",
      routePath: "/sales/orders/:id",
    });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Dispatch order/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Dispatch order/i }));
    expect(dispatchCalled).toBe(0);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Confirm dispatch/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Confirm dispatch/i }));
    await waitFor(() => {
      expect(dispatchCalled).toBe(1);
    });
    unmount();

    // 2. Invoice void confirmation
    renderWithAppProviders(<InvoicesPage />);
    await waitFor(() => {
      expect(screen.getByText("INV-1")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText("INV-1"));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Void invoice/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Void invoice/i }));
    expect(voidCalled).toBe(0);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Void & reverse/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Void & reverse/i }));
    await waitFor(() => {
      expect(voidCalled).toBe(1);
    });
  });

  it("handles centralized 401 (clears memory token -> /login) and 403 (shows trace error / AccessDenied)", async () => {
    const financeUser = makeUser("finance");
    setAccessToken("expired-tok");

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/auth/session/")) return jsonResponse({ authenticated: true });
        if (url.includes("/auth/refresh/")) {
          // Suppose refresh fails on subsequent API call or boots user
          return jsonResponse({ access: "jwt-fin", user: financeUser });
        }
        if (url.includes("/finance/invoices/")) {
          return jsonResponse(
            {
              error: {
                code: "permission_denied",
                message: "Forbidden by policy.",
                trace_id: "trc-403-deny",
              },
            },
            403
          );
        }
        return jsonResponse({ count: 0, results: [] });
      })
    );

    const { unmount } = renderWithAppProviders(<InvoicesPage />);
    await waitFor(() => {
      expect(screen.getByText(/Forbidden by policy\./i)).toBeInTheDocument();
      expect(screen.getByText(/trc-403-deny/i)).toBeInTheDocument();
    });
    unmount();

    // Now simulate unrecoverable 401 during protected fetch
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/auth/session/")) return jsonResponse({ authenticated: true });
        if (url.includes("/auth/refresh/")) {
          return jsonResponse({ error: { code: "token_not_valid" } }, 401);
        }
        return jsonResponse({ error: { code: "not_authenticated" } }, 401);
      })
    );

    renderWithAppProviders(<SalesOrdersPage />, { initialRoute: "/sales/orders" });
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /Apex Timber & Furniture ERP/i })).toBeInTheDocument();
    });
  });
});
