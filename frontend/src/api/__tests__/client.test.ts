import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearAccessToken, getAccessToken, setAccessToken } from "../../auth/tokenStore";
import { getNavGroupsForRole, type UserRole } from "../../config/navigation";
import {
  ApiError,
  apiRequest,
  configureApiAuthHandlers,
  logoutSession,
} from "../client";

describe("Frontend security and auth client", () => {
  beforeEach(() => {
    clearAccessToken();
    window.localStorage.clear();
    window.sessionStorage.clear();
    document.cookie = "csrftoken=csrf-test-token; path=/";
  });

  afterEach(() => {
    vi.restoreAllMocks();
    configureApiAuthHandlers({});
  });

  it("keeps JWT access token in memory only and never in Web Storage", () => {
    setAccessToken("jwt-secret-memory-only");
    expect(getAccessToken()).toBe("jwt-secret-memory-only");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    clearAccessToken();
    expect(getAccessToken()).toBeNull();
  });

  it("performs single-flight silent refresh with X-CSRFToken on 401 and retries", async () => {
    setAccessToken("expired-jwt");
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/v1/accounts/auth/refresh/") {
        const headers = new Headers(init?.headers);
        expect(headers.get("X-CSRFToken")).toBe("csrf-test-token");
        expect(init?.credentials).toBe("same-origin");
        return new Response(JSON.stringify({ access: "fresh-jwt" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      const authHeader = new Headers(init?.headers).get("Authorization");
      if (authHeader === "Bearer fresh-jwt") {
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({ error: { code: "token_not_valid", message: "Expired", trace_id: "t-1" } }),
        { status: 401, headers: { "Content-Type": "application/json" } }
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const [res1, res2] = await Promise.all([
      apiRequest<{ ok: boolean }>("/api/v1/reporting/dashboard/"),
      apiRequest<{ ok: boolean }>("/api/v1/reporting/dashboard/"),
    ]);

    expect(res1.ok).toBe(true);
    expect(res2.ok).toBe(true);
    const refreshCalls = fetchMock.mock.calls.filter(
      ([url]) => url === "/api/v1/accounts/auth/refresh/"
    );
    expect(refreshCalls).toHaveLength(1);
    expect(getAccessToken()).toBe("fresh-jwt");
  });

  it("routes 403 and unrecoverable 401 centrally with traceId", async () => {
    const onUnauthorized = vi.fn();
    const onForbidden = vi.fn();
    configureApiAuthHandlers({ onUnauthorized, onForbidden });
    setAccessToken("valid-jwt");

    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            error: {
              code: "permission_denied",
              message: "Role lacks access",
              trace_id: "trc-forbidden-9",
            },
          }),
          { status: 403, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    await expect(apiRequest("/api/v1/finance/invoices/")).rejects.toMatchObject<Partial<ApiError>>({
      status: 403,
      code: "permission_denied",
      traceId: "trc-forbidden-9",
    });
    expect(onForbidden).toHaveBeenCalledTimes(1);
    expect(onUnauthorized).not.toHaveBeenCalled();

    setAccessToken("stale-jwt");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (String(input) === "/api/v1/accounts/auth/refresh/") {
          return new Response(JSON.stringify({ detail: "Invalid cookie" }), { status: 401 });
        }
        return new Response(
          JSON.stringify({ error: { code: "not_authenticated", trace_id: "trc-401" } }),
          { status: 401 }
        );
      })
    );

    await expect(apiRequest("/api/v1/reporting/dashboard/")).rejects.toMatchObject<Partial<ApiError>>({
      status: 401,
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBeNull();
  });

  it("sends CSRF token and clears memory token on logout", async () => {
    setAccessToken("active-jwt");
    const fetchMock = vi.fn<
      (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>
    >(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await logoutSession();
    expect(getAccessToken()).toBeNull();
    const call = fetchMock.mock.calls[0];
    expect(call).toBeDefined();
    const [url, init] = call!;
    expect(url).toBe("/api/v1/accounts/auth/logout/");
    const headers = new Headers(init?.headers);
    expect(headers.get("X-CSRFToken")).toBe("csrf-test-token");
    expect(headers.get("Authorization")).toBe("Bearer active-jwt");
  });

  it("filters sidebar navigation items per role", () => {
    const itemIds = (role: UserRole) =>
      getNavGroupsForRole(role).flatMap((g) => g.items.map((i) => i.id));

    expect(itemIds("sales")).toEqual(["dashboard", "orders", "customers", "stock"]);
    expect(itemIds("warehouse")).toEqual([
      "dashboard",
      "orders",
      "stock",
      "requisitions",
      "workOrders",
    ]);
    expect(itemIds("procurement")).toEqual([
      "dashboard",
      "stock",
      "requisitions",
      "workOrders",
    ]);
    expect(itemIds("production")).toEqual([
      "dashboard",
      "stock",
      "requisitions",
      "workOrders",
    ]);
    expect(itemIds("finance")).toContain("invoices");
    expect(itemIds("finance")).not.toContain("usersAudit");
    expect(itemIds("manager")).toContain("usersAudit");
    expect(itemIds("admin")).toContain("usersAudit");
  });
});
