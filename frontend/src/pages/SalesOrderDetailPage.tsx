import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { ArrowLeft, CheckCircle2, FileText, Truck, XCircle } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, apiRequest } from "../api/client";
import type {
  EntityTimelineEntry,
  EntityTimelineResponse,
  SalesOrder,
  SalesOrderLifecycle,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuditTimeline } from "../components/ui/AuditTimeline";
import { Button } from "../components/ui/Button";
import { DataTable } from "../components/ui/DataTable";
import { useFeedback } from "../components/ui/FeedbackContext";
import { PageHeader, Panel } from "../components/ui/FormControls";
import { OrderLifecycleStepper, type LifecycleStageItem } from "../components/ui/OrderLifecycleStepper";
import { KpiRowSkeleton, TableSkeleton } from "../components/ui/Skeleton";
import { StatusBadge, type BadgeSeverity } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";
import { formatDateTime, formatMoney, formatQuantity } from "../lib/format";

type OrderLineRow = SalesOrder["lines"][number] & Record<string, unknown>;

const ORDER_STATUS_SEVERITY: Record<string, BadgeSeverity> = {
  draft: "neutral",
  reserved: "info",
  dispatched: "success",
  cancelled: "danger",
};

const LINE_COLUMNS: ColumnDef<OrderLineRow, unknown>[] = [
  {
    accessorKey: "product_sku",
    header: "SKU",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-medium text-ink">{row.original.product_sku}</span>
    ),
  },
  { accessorKey: "product_name", header: "Product" },
  {
    accessorKey: "quantity",
    header: "Qty",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatQuantity(row.original.quantity)}</span>
    ),
  },
  {
    accessorKey: "unit_price_snapshot",
    header: "Unit Price",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">
        {formatMoney(row.original.unit_price_snapshot, row.original.currency)}
      </span>
    ),
  },
  {
    accessorKey: "line_total",
    header: "Line Total",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono font-semibold tabular-nums">
        {formatMoney(row.original.line_total, row.original.currency)}
      </span>
    ),
  },
];

export default function SalesOrderDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const { pushToast, confirmAction } = useFeedback();

  const orderQuery = useQuery({
    queryKey: ["sales", "order", id],
    queryFn: () => apiRequest<SalesOrder>(`/api/v1/sales/orders/${id}/`),
    enabled: Boolean(id),
  });

  const lifecycleQuery = useQuery({
    queryKey: ["sales", "order-lifecycle", id],
    queryFn: () => apiRequest<SalesOrderLifecycle>(`/api/v1/sales/orders/${id}/lifecycle/`),
    enabled: Boolean(id),
  });

  const timelineQuery = useQuery({
    queryKey: ["audit", "timeline", "sales.SalesOrder", id],
    queryFn: () =>
      apiRequest<EntityTimelineResponse>(
        `/api/v1/audit/entity-timeline/?target_type=sales.SalesOrder&target_id=${id}`
      ),
    enabled: Boolean(id),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["sales", "order", id] });
    queryClient.invalidateQueries({ queryKey: ["sales", "order-lifecycle", id] });
    queryClient.invalidateQueries({ queryKey: ["audit", "timeline", "sales.SalesOrder", id] });
    queryClient.invalidateQueries({ queryKey: ["sales", "orders"] });
    queryClient.invalidateQueries({ queryKey: ["reporting", "dashboard"] });
  };

  const reserveMutation = useMutation({
    mutationFn: () =>
      apiRequest<SalesOrder>(`/api/v1/sales/orders/${id}/reserve/`, { method: "POST", body: {} }),
    onSuccess: (updated) => {
      invalidateAll();
      pushToast({ tone: "success", title: "Stock reserved", detail: updated.order_number });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const dispatchMutation = useMutation({
    mutationFn: () =>
      apiRequest<SalesOrder>(`/api/v1/sales/orders/${id}/dispatch/`, { method: "POST", body: {} }),
    onSuccess: (updated) => {
      invalidateAll();
      pushToast({
        tone: "success",
        title: "Order dispatched",
        detail: `${updated.order_number} COGS posted to GL`,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const cancelMutation = useMutation({
    mutationFn: () =>
      apiRequest<SalesOrder>(`/api/v1/sales/orders/${id}/cancel/`, {
        method: "POST",
        body: { reason: "Cancelled by operator" },
      }),
    onSuccess: (updated) => {
      invalidateAll();
      pushToast({
        tone: "success",
        title: "Order cancelled",
        detail: `${updated.order_number} reservations released`,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  if (orderQuery.isLoading) {
    return (
      <div className="space-y-6">
        <KpiRowSkeleton count={3} />
        <TableSkeleton rows={4} cols={5} />
      </div>
    );
  }

  if (orderQuery.error instanceof ApiError) {
    return (
      <TraceErrorBanner
        code={orderQuery.error.code}
        message={orderQuery.error.message}
        traceId={orderQuery.error.traceId}
        onRetry={() => orderQuery.refetch()}
      />
    );
  }

  const order = orderQuery.data;
  if (!order) {
    return null;
  }

  const canReserve =
    order.status === "draft" && user && ["sales", "manager", "admin"].includes(user.role);
  const canDispatch =
    order.status === "reserved" && user && ["warehouse", "manager", "admin"].includes(user.role);
  const canCancel =
    ["draft", "reserved"].includes(order.status) &&
    user &&
    ["sales", "manager", "admin"].includes(user.role);
  const canInvoice =
    order.status === "dispatched" && user && ["finance", "manager", "admin"].includes(user.role);

  const stages: LifecycleStageItem[] = (lifecycleQuery.data?.stages ?? []).map((s) => ({
    key: s.key,
    label: s.label,
    state: s.state,
    reference: s.reference,
    timestamp: s.timestamp,
  }));

  const timelineEntries: EntityTimelineEntry[] = timelineQuery.data?.results ?? [];

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2">
        <Button
          variant="ghost"
          size="sm"
          icon={<ArrowLeft className="h-4 w-4" aria-hidden="true" />}
          onClick={() => navigate("/sales/orders")}
        >
          Back to orders
        </Button>
      </div>

      <PageHeader
        title={order.order_number}
        subtitle={`${order.customer_code} — ${order.customer_name} | Warehouse ${order.warehouse_code}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              label={order.status}
              severity={ORDER_STATUS_SEVERITY[order.status] ?? "neutral"}
            />
            {canReserve && (
              <Button
                variant="primary"
                icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                loading={reserveMutation.isPending}
                onClick={() => reserveMutation.mutate()}
              >
                Reserve stock
              </Button>
            )}
            {canDispatch && (
              <Button
                variant="primary"
                icon={<Truck className="h-4 w-4" aria-hidden="true" />}
                loading={dispatchMutation.isPending}
                onClick={() =>
                  confirmAction({
                    title: `Dispatch ${order.order_number}?`,
                    description:
                      "This issues reserved inventory and posts Cost of Goods Sold to the general ledger.",
                    confirmLabel: "Confirm dispatch",
                    onConfirm: async () => {
                      await dispatchMutation.mutateAsync();
                    },
                  })
                }
              >
                Dispatch order
              </Button>
            )}
            {canInvoice && (
              <Button
                variant="primary"
                icon={<FileText className="h-4 w-4" aria-hidden="true" />}
                onClick={() => navigate(`/finance/invoices?sales_order_id=${order.id}`)}
              >
                Create invoice
              </Button>
            )}
            {canCancel && (
              <Button
                variant="danger"
                icon={<XCircle className="h-4 w-4" aria-hidden="true" />}
                loading={cancelMutation.isPending}
                onClick={() =>
                  confirmAction({
                    title: `Cancel ${order.order_number}?`,
                    description:
                      "Cancelling immediately releases reserved stock back to available inventory.",
                    confirmLabel: "Cancel order",
                    destructive: true,
                    onConfirm: async () => {
                      await cancelMutation.mutateAsync();
                    },
                  })
                }
              >
                Cancel order
              </Button>
            )}
          </div>
        }
      />

      {stages.length > 0 && <OrderLifecycleStepper stages={stages} />}

      <Panel>
        <dl className="m-0 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div>
            <dt className="text-xs text-ink-secondary">Created By</dt>
            <dd className="m-0 mt-1 text-sm font-medium text-ink">{order.created_by_username}</dd>
          </div>
          <div>
            <dt className="text-xs text-ink-secondary">Reserved At</dt>
            <dd className="m-0 mt-1 text-sm text-ink">{formatDateTime(order.reserved_at)}</dd>
          </div>
          <div>
            <dt className="text-xs text-ink-secondary">Dispatched At</dt>
            <dd className="m-0 mt-1 text-sm text-ink">{formatDateTime(order.dispatched_at)}</dd>
          </div>
          <div>
            <dt className="text-xs text-ink-secondary">Order Total</dt>
            <dd className="m-0 mt-1 font-mono text-base font-semibold tabular-nums text-ink">
              {formatMoney(order.total_amount, order.currency)}
            </dd>
          </div>
        </dl>
      </Panel>

      <Tabs.Root defaultValue="lines" className="space-y-4">
        <Tabs.List className="flex gap-2 border-b border-border pb-2" aria-label="Order sections">
          <Tabs.Trigger
            value="lines"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Order Lines ({order.lines.length})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="timeline"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Activity Timeline ({timelineEntries.length})
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="lines">
          <DataTable<OrderLineRow>
            ariaLabel="Sales order lines"
            data={order.lines as OrderLineRow[]}
            columns={LINE_COLUMNS}
            enableCsvExport={false}
            enableColumnToggle={false}
          />
        </Tabs.Content>

        <Tabs.Content value="timeline">
          <AuditTimeline entries={timelineEntries} />
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}
