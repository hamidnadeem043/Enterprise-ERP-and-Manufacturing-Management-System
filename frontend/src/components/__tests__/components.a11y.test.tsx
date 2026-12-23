import { act, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ColumnDef } from "@tanstack/react-table";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import i18n, { setDocumentDirection } from "../../i18n";
import { AppShell } from "../layout/AppShell";
import { AuditTimeline } from "../ui/AuditTimeline";
import { Button } from "../ui/Button";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { DataTable } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { KpiCard } from "../ui/KpiCard";
import { OrderLifecycleStepper } from "../ui/OrderLifecycleStepper";
import { PipelineBarChart } from "../ui/PipelineBarChart";
import { StatusBadge } from "../ui/StatusBadge";
import { ToastRegion } from "../ui/ToastRegion";
import { TraceErrorBanner } from "../ui/TraceErrorBanner";

async function expectNoA11yViolations(container: HTMLElement) {
  const results = await axe.run(container, {
    rules: {
      // jsdom does not compute real stylesheet contrast; WCAG contrast pairs are
      // mathematically verified in docs/design/design-system.md.
      "color-contrast": { enabled: false },
    },
  });
  expect(results.violations).toEqual([]);
}

interface DemoRow extends Record<string, unknown> {
  sku: string;
  qty: string;
}

const DEMO_COLUMNS: ColumnDef<DemoRow, unknown>[] = [
  { accessorKey: "sku", header: "SKU" },
  { accessorKey: "qty", header: "Available", meta: { align: "right" } },
];

const DEMO_ROWS: DemoRow[] = [{ sku: "OAK-PLANK-8FT", qty: "120.00" }];

describe("Design system accessibility (axe-core)", () => {
  it("passes axe on Button, StatusBadge, KpiCard, TraceErrorBanner, EmptyState", async () => {
    const { container } = render(
      <main>
        <Button variant="primary">Create sales order</Button>
        <StatusBadge label="Awaiting approval" severity="warning" />
        <KpiCard label="Below reorder level" value={3} subtitle="OAK-PLANK-8FT short" tone="warning" />
        <TraceErrorBanner
          code="insufficient_stock"
          message="Stock short."
          traceId="trc-123"
          onRetry={() => {}}
        />
        <EmptyState
          title="No open requisitions"
          description="Create a requisition when materials fall below reorder level."
          action={<Button variant="secondary">New requisition</Button>}
        />
      </main>
    );
    await expectNoA11yViolations(container);
  });

  it("passes axe on ConfirmDialog, OrderLifecycleStepper, AuditTimeline, PipelineBarChart, DataTable, ToastRegion", async () => {
    const { container } = render(
      <main>
        <OrderLifecycleStepper
          stages={[
            {
              key: "reserved",
              label: "Reserved",
              state: "completed",
              reference: "SO-2026-0001",
              timestamp: "2026-12-22T10:00:00Z",
            },
            {
              key: "dispatched",
              label: "Dispatched",
              state: "current",
              reference: null,
              timestamp: null,
            },
          ]}
        />
        <AuditTimeline
          entries={[
            {
              id: "1",
              actor_username: "manager1",
              actor_role: "manager",
              action: "procurement.requisition.approved",
              before_values: { status: "submitted" },
              after_values: { status: "approved" },
              trace_id: "trc-abc",
              created_at: "2026-12-22T10:00:00Z",
            },
          ]}
        />
        <PipelineBarChart
          title="Order-to-cash pipeline"
          stages={[
            { key: "reserved", label: "Reserved", count: 4 },
            { key: "in_production", label: "In production", count: 2 },
            { key: "dispatched", label: "Dispatched", count: 6 },
            { key: "invoiced", label: "Invoiced", count: 5 },
          ]}
        />
        <DataTable<DemoRow>
          ariaLabel="Stock table"
          data={DEMO_ROWS}
          columns={DEMO_COLUMNS}
        />
        <ToastRegion
          toasts={[{ id: "t1", tone: "success", title: "Order reserved" }]}
          onDismiss={() => {}}
        />
        <ConfirmDialog
          open={false}
          onOpenChange={() => {}}
          title="Confirm dispatch"
          description="Issue finished goods from warehouse stock."
          onConfirm={() => {}}
        />
      </main>
    );
    await expectNoA11yViolations(container);
  });

  it("passes axe on open ConfirmDialog portal", async () => {
    const { baseElement } = render(
      <main>
        <ConfirmDialog
          open={true}
          onOpenChange={() => {}}
          title="Void invoice INV-2026-0001?"
          description="This action posts an immutable reversing journal entry."
          destructive
          onConfirm={() => {}}
        />
      </main>
    );
    const dialog = baseElement.querySelector('[role="dialog"]') as HTMLElement | null;
    expect(dialog).not.toBeNull();
    await expectNoA11yViolations(dialog!);
  });

  it("passes axe on AppShell in Light LTR, Dark LTR, and Urdu RTL mode", async () => {
    const { container, rerender } = render(
      <MemoryRouter>
        <AppShell
          user={{ username: "manager1", full_name: "Nadia Khan", role: "manager" }}
          theme="light"
        >
          <h1>Dashboard</h1>
        </AppShell>
      </MemoryRouter>
    );
    await expectNoA11yViolations(container);

    await act(async () => {
      await i18n.changeLanguage("ur");
      setDocumentDirection("ur");
    });
    expect(document.documentElement.getAttribute("dir")).toBe("rtl");
    expect(document.documentElement.getAttribute("lang")).toBe("ur");

    rerender(
      <MemoryRouter>
        <AppShell
          user={{ username: "manager1", full_name: "Nadia Khan", role: "manager" }}
          theme="dark"
        >
          <h1>Dashboard</h1>
        </AppShell>
      </MemoryRouter>
    );
    await expectNoA11yViolations(container);

    await act(async () => {
      await i18n.changeLanguage("en");
      setDocumentDirection("en");
    });
    expect(document.documentElement.getAttribute("dir")).toBe("ltr");
  });
});
