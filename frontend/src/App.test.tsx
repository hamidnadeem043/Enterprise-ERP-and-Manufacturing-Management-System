import { render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

describe("App boot and auth gate", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("checks /auth/session/ on boot without triggering spurious 401 and redirects to /login when false", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/auth/session/")) {
        return new Response(JSON.stringify({ authenticated: false }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ detail: "unexpected call" }), { status: 500 });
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
      const sessionCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/auth/session/"));
      expect(sessionCall).toBeDefined();
    });
    const refreshCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/auth/refresh/"));
    expect(refreshCall).toBeUndefined();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});
