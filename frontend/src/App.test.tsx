import { render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

describe("App boot and auth gate", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("attempts silent cookie refresh on boot and redirects unauthenticated user to /login", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/auth/csrf/")) {
        return new Response(JSON.stringify({ csrf_token: "test-csrf" }), { status: 200 });
      }
      return new Response(JSON.stringify({ error: { code: "not_authenticated" } }), { status: 401 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { findByRole } = render(<App />);
    const heading = await findByRole(
      "heading",
      { level: 1, name: /Apex Timber & Furniture ERP/i },
      { timeout: 5000 }
    );
    expect(heading).toBeInTheDocument();

    await waitFor(() => {
      const refreshCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/auth/refresh/"));
      expect(refreshCall).toBeDefined();
    });
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});
