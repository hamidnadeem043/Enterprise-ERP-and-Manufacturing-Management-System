import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { ArrowRight, Search } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, apiRequest } from "../api/client";
import type {
  DashboardSummary,
  GlobalSearchResponse,
  NeedsAttentionItem,
  SearchMatch,
} from "../api/types";
import { Button } from "../components/ui/Button";
import { DataTable } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { PageHeader, Panel } from "../components/ui/FormControls";
import { KpiCard } from "../components/ui/KpiCard";
import { PipelineBarChart, type PipelineStageDatum } from "../components/ui/PipelineBarChart";
import { KpiRowSkeleton, TableSkeleton } from "../components/ui/Skeleton";
import { StatusBadge } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";
import { ValuationBarChart, type ValuationCategoryDatum } from "../components/ui/ValuationBarChart";
import { formatMoney } from "../lib/format";

const VALUATION_LABELS: Record<string, string> = {
  raw_material: "Raw Materials",
  component: "Components",
  finished_good: "Finished Goods",
};

const ATTENTION_COLUMNS: ColumnDef<NeedsAttentionItem & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "document_number",
    header: "Reference",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-medium text-ink">
        {row.original.document_number}
      </span>
    ),
  },
  {
    accessorKey: "issue",
    header: "Issue",
  },
  {
    accessorKey: "status_label",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge label={row.original.status_label} severity={row.original.severity} />
    ),
  },
];

function renderSearchGroup(
  label: string,
  items: SearchMatch[],
  onSelect: (route: string) => void
) {
  if (items.length === 0) {
    return null;
  }
  return (
    <div key={label} className="space-y-2">
      <h3 className="m-0 text-xs font-semibold uppercase tracking-wider text-ink-secondary">
        {label}
      </h3>
      <ul className="m-0 list-none space-y-1.5 p-0">
        {items.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              onClick={() => onSelect(item.route)}
              className="flex w-full items-center justify-between rounded-control border border-border bg-canvas px-3 py-2 text-start text-sm text-ink hover:bg-surface-subtle"
            >
              <span>
                <span className="font-mono font-medium">{item.code}</span>{" "}
                <span className="text-ink-secondary">— {item.label}</span>
              </span>
              <span className="flex items-center gap-2">
                <StatusBadge label={item.status} severity="neutral" />
                <ArrowRight className="h-3.5 w-3.5 text-ink-secondary" aria-hidden="true" />
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function DashboardPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const searchQuery = (searchParams.get("q") ?? "").trim();
  const [dismissedQuery, setDismissedQuery] = useState("");

  const dashboardQuery = useQuery({
    queryKey: ["reporting", "dashboard"],
    queryFn: () => apiRequest<DashboardSummary>("/api/v1/reporting/dashboard/"),
  });

  const globalSearchQuery = useQuery({
    queryKey: ["reporting", "search", searchQuery],
    queryFn: () =>
      apiRequest<GlobalSearchResponse>(
        `/api/v1/reporting/search/?q=${encodeURIComponent(searchQuery)}`
      ),
    enabled: searchQuery.length >= 2 && searchQuery !== dismissedQuery,
  });

  const data = dashboardQuery.data;
  const kpis = data?.kpis;

  const pipelineStages: PipelineStageDatum[] = data
    ? [
        { key: "reserved", label: t("stepper.reserved"), count: data.pipeline.reserved ?? 0 },
        { key: "in_production", label: "In production", count: data.pipeline.in_production ?? 0 },
        { key: "dispatched", label: t("stepper.dispatched"), count: data.pipeline.dispatched ?? 0 },
        { key: "invoiced", label: t("stepper.invoiced"), count: data.pipeline.invoiced ?? 0 },
      ]
    : [];

  const valuationData: ValuationCategoryDatum[] = (data?.valuation_by_type ?? []).map((item) => ({
    product_type: item.product_type,
    label: VALUATION_LABELS[item.product_type] ?? item.product_type,
    total_value: Number(item.total_value),
  }));

  const searchMatchesCount = globalSearchQuery.data
    ? globalSearchQuery.data.products.length +
      globalSearchQuery.data.sales_orders.length +
      globalSearchQuery.data.requisitions.length +
      globalSearchQuery.data.purchase_orders.length +
      globalSearchQuery.data.work_orders.length +
      globalSearchQuery.data.invoices.length
    : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("dashboard.title")}
        subtitle={
          data
            ? `Active facility: ${data.warehouse_label}`
            : "Operational metrics, pipeline status, and action queue"
        }
        actions={
          <Button variant="secondary" onClick={() => dashboardQuery.refetch()}>
            Refresh
          </Button>
        }
      />

      {searchQuery.length >= 2 && searchQuery !== dismissedQuery && (
        <Panel
          title={`Search results for "${searchQuery}"`}
          actions={
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setDismissedQuery(searchQuery);
                setSearchParams({});
              }}
            >
              Clear search
            </Button>
          }
        >
          {globalSearchQuery.isLoading ? (
            <TableSkeleton rows={3} cols={3} />
          ) : globalSearchQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={globalSearchQuery.error.code}
              message={globalSearchQuery.error.message}
              traceId={globalSearchQuery.error.traceId}
              onRetry={() => globalSearchQuery.refetch()}
            />
          ) : searchMatchesCount === 0 ? (
            <EmptyState
              title="No matching workspace records"
              description="No products, orders, requisitions, work orders, or invoices matched inside your role scope."
              icon={<Search className="h-5 w-5" aria-hidden="true" />}
            />
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {renderSearchGroup("Products", globalSearchQuery.data!.products, navigate)}
              {renderSearchGroup("Sales Orders", globalSearchQuery.data!.sales_orders, navigate)}
              {renderSearchGroup("Requisitions", globalSearchQuery.data!.requisitions, navigate)}
              {renderSearchGroup(
                "Purchase Orders",
                globalSearchQuery.data!.purchase_orders,
                navigate
              )}
              {renderSearchGroup("Work Orders", globalSearchQuery.data!.work_orders, navigate)}
              {renderSearchGroup("Invoices", globalSearchQuery.data!.invoices, navigate)}
            </div>
          )}
        </Panel>
      )}

      {dashboardQuery.isLoading ? (
        <div className="space-y-6">
          <KpiRowSkeleton count={4} />
          <TableSkeleton rows={4} cols={3} />
        </div>
      ) : dashboardQuery.error instanceof ApiError ? (
        <TraceErrorBanner
          code={dashboardQuery.error.code}
          message={dashboardQuery.error.message}
          traceId={dashboardQuery.error.traceId}
          onRetry={() => dashboardQuery.refetch()}
        />
      ) : data && kpis ? (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label={t("dashboard.openOrders")}
              value={kpis.open_orders_count ?? "Restricted"}
              subtitle={
                kpis.reserved_orders_count !== null
                  ? `${kpis.reserved_orders_count} reserved for fulfillment`
                  : "Scope locked to sales roles"
              }
              tone="default"
            />
            <KpiCard
              label={t("dashboard.belowReorder")}
              value={kpis.below_reorder_count}
              subtitle={kpis.below_reorder_summary}
              tone={kpis.below_reorder_count > 0 ? "warning" : "default"}
            />
            <KpiCard
              label={t("dashboard.pendingApprovals")}
              value={kpis.pending_approvals_count ?? "Restricted"}
              subtitle={
                kpis.in_production_count !== null
                  ? `${kpis.in_production_count} active work orders`
                  : "Requisitions & manual journals"
              }
              tone="brand"
            />
            <KpiCard
              label={t("dashboard.receivables")}
              value={
                kpis.receivables_total !== null
                  ? formatMoney(kpis.receivables_total)
                  : "Restricted"
              }
              subtitle={
                kpis.overdue_invoices_count !== null
                  ? `${kpis.overdue_invoices_count} overdue (${formatMoney(kpis.overdue_receivables_total ?? "0")})`
                  : "Visible to finance & manager"
              }
              tone="default"
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <PipelineBarChart title={t("dashboard.pipelineTitle")} stages={pipelineStages} />
            <ValuationBarChart title={t("dashboard.valuationTitle")} data={valuationData} />
          </div>

          <div className="space-y-3">
            <h2 className="m-0 text-base font-semibold text-ink">
              {t("dashboard.attentionTitle")}
            </h2>
            <DataTable<NeedsAttentionItem & Record<string, unknown>>
              ariaLabel={t("dashboard.attentionTitle")}
              data={(data.needs_attention ?? []) as (NeedsAttentionItem & Record<string, unknown>)[]}
              columns={ATTENTION_COLUMNS}
              emptyTitle="Nothing requires immediate action"
              emptyDescription="All inventory balances, approvals, and open invoices are within expected thresholds."
              onRowClick={(row) => navigate(row.route)}
            />
          </div>
        </>
      ) : null}
    </div>
  );
}
