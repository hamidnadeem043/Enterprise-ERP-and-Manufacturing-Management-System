import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { CheckCircle2, Factory, Play, Plus, XCircle } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, apiRequest } from "../api/client";
import type {
  BillOfMaterials,
  EntityTimelineResponse,
  Paginated,
  Product,
  Warehouse,
  WorkOrder,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuditTimeline } from "../components/ui/AuditTimeline";
import { Button } from "../components/ui/Button";
import { DataTable } from "../components/ui/DataTable";
import { useFeedback } from "../components/ui/FeedbackContext";
import {
  Field,
  ModalDialog,
  PageHeader,
  Panel,
  SelectInput,
  TextInput,
} from "../components/ui/FormControls";
import { TableSkeleton } from "../components/ui/Skeleton";
import { StatusBadge, type BadgeSeverity } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";
import { formatMoney, formatQuantity } from "../lib/format";

const WO_SEVERITY: Record<string, BadgeSeverity> = {
  planned: "neutral",
  released: "info",
  in_progress: "warning",
  completed: "success",
  cancelled: "danger",
};

const createWoSchema = z.object({
  product_id: z.string().min(1, "Finished product is required."),
  warehouse_id: z.string().min(1, "Warehouse is required."),
  quantity_planned: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) > 0, "Planned quantity must be > 0."),
  notes: z.string().max(300).optional(),
});
type CreateWoForm = z.infer<typeof createWoSchema>;

const produceSchema = z.object({
  quantity_produced: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) > 0, "Produced quantity must be > 0."),
  notes: z.string().max(300).optional(),
});
type ProduceForm = z.infer<typeof produceSchema>;

const WO_COLUMNS: ColumnDef<WorkOrder & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "work_order_number",
    header: "Work Order #",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">
        {row.original.work_order_number}
      </span>
    ),
  },
  {
    accessorKey: "product_sku",
    header: "SKU",
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.product_sku}</span>,
  },
  { accessorKey: "product_name", header: "Product" },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        label={row.original.status.replace("_", " ")}
        severity={WO_SEVERITY[row.original.status] ?? "neutral"}
      />
    ),
  },
  {
    accessorKey: "quantity_planned",
    header: "Planned",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatQuantity(row.original.quantity_planned)}</span>
    ),
  },
  {
    accessorKey: "quantity_produced",
    header: "Produced",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">
        {formatQuantity(row.original.quantity_produced)}
      </span>
    ),
  },
];

const BOM_COLUMNS: ColumnDef<BillOfMaterials & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "product_sku",
    header: "Finished SKU",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">{row.original.product_sku}</span>
    ),
  },
  { accessorKey: "product_name", header: "Product Name" },
  { accessorKey: "version", header: "Version" },
  {
    accessorKey: "is_active",
    header: "Active",
    cell: ({ row }) => (
      <StatusBadge
        label={row.original.is_active ? "Active BOM" : "Archived"}
        severity={row.original.is_active ? "success" : "neutral"}
      />
    ),
  },
  {
    accessorKey: "lines",
    header: "Components",
    cell: ({ row }) => (
      <span className="font-mono text-xs">{row.original.lines.length} lines</span>
    ),
  },
];

export default function WorkOrdersPage() {
  const { user } = useAuth();
  const { pushToast, confirmAction } = useFeedback();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [selectedWo, setSelectedWo] = useState<WorkOrder | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [produceOpen, setProduceOpen] = useState(false);
  const [produceKey, setProduceKey] = useState(() => crypto.randomUUID());
  const [modalError, setModalError] = useState<ApiError | null>(null);

  const canWriteProduction = user
    ? ["production", "manager", "admin"].includes(user.role)
    : false;

  const woQuery = useQuery({
    queryKey: ["manufacturing", "work-orders", search],
    queryFn: () => {
      const qs = new URLSearchParams({ page_size: "50" });
      if (search.trim()) qs.set("search", search.trim());
      return apiRequest<Paginated<WorkOrder>>(`/api/v1/manufacturing/work-orders/?${qs.toString()}`);
    },
  });

  const bomQuery = useQuery({
    queryKey: ["manufacturing", "boms"],
    queryFn: () => apiRequest<Paginated<BillOfMaterials>>("/api/v1/manufacturing/boms/?page_size=50"),
  });

  const productsQuery = useQuery({
    queryKey: ["inventory", "products", "finished_good"],
    queryFn: () =>
      apiRequest<Paginated<Product>>("/api/v1/inventory/products/?product_type=finished_good&page_size=50"),
    enabled: createOpen,
  });

  const warehousesQuery = useQuery({
    queryKey: ["inventory", "warehouses"],
    queryFn: () => apiRequest<Paginated<Warehouse>>("/api/v1/inventory/warehouses/?page_size=50"),
    enabled: createOpen,
  });

  const timelineQuery = useQuery({
    queryKey: ["audit", "timeline", "manufacturing.WorkOrder", selectedWo?.id],
    queryFn: () =>
      apiRequest<EntityTimelineResponse>(
        `/api/v1/audit/entity-timeline/?target_type=manufacturing.WorkOrder&target_id=${selectedWo!.id}`
      ),
    enabled: Boolean(selectedWo),
  });

  const invalidateManufacturing = () => {
    queryClient.invalidateQueries({ queryKey: ["manufacturing"] });
    queryClient.invalidateQueries({ queryKey: ["inventory"] });
    queryClient.invalidateQueries({ queryKey: ["reporting", "dashboard"] });
    queryClient.invalidateQueries({ queryKey: ["audit"] });
  };

  const woForm = useForm<CreateWoForm>({
    resolver: zodResolver(createWoSchema),
    defaultValues: { product_id: "", warehouse_id: "", quantity_planned: "5", notes: "" },
  });

  const produceForm = useForm<ProduceForm>({
    resolver: zodResolver(produceSchema),
    defaultValues: { quantity_produced: "1", notes: "" },
  });

  const createWoMutation = useMutation({
    mutationFn: (vals: CreateWoForm) =>
      apiRequest<WorkOrder>("/api/v1/manufacturing/work-orders/", { method: "POST", body: vals }),
    onSuccess: (created) => {
      invalidateManufacturing();
      setSelectedWo(created);
      setCreateOpen(false);
      setModalError(null);
      woForm.reset();
      pushToast({
        tone: "success",
        title: "Work order planned",
        detail: created.work_order_number,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) setModalError(err);
    },
  });

  const actionMutation = useMutation({
    mutationFn: ({
      woId,
      action,
      body = {},
    }: {
      woId: string;
      action: "release" | "complete" | "cancel";
      body?: unknown;
    }) =>
      apiRequest<WorkOrder>(`/api/v1/manufacturing/work-orders/${woId}/${action}/`, {
        method: "POST",
        body,
      }),
    onSuccess: (updated, vars) => {
      invalidateManufacturing();
      setSelectedWo(updated);
      pushToast({
        tone: "success",
        title: `Work order ${vars.action}d`,
        detail: updated.work_order_number,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const produceMutation = useMutation({
    mutationFn: (vals: ProduceForm) =>
      apiRequest<WorkOrder>(`/api/v1/manufacturing/work-orders/${selectedWo!.id}/produce/`, {
        method: "POST",
        headers: { "Idempotency-Key": produceKey },
        body: vals,
      }),
    onSuccess: (updated) => {
      invalidateManufacturing();
      setSelectedWo(updated);
      setProduceKey(crypto.randomUUID());
      setProduceOpen(false);
      setModalError(null);
      produceForm.reset();
      pushToast({
        tone: "success",
        title: "Production output recorded",
        detail: `${updated.work_order_number}: consumed raw stock and capitalized finished goods.`,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) setModalError(err);
    },
  });

  const woRows = (woQuery.data?.results ?? []) as (WorkOrder & Record<string, unknown>)[];
  const bomRows = (bomQuery.data?.results ?? []) as (BillOfMaterials & Record<string, unknown>)[];
  const activeWo = selectedWo ? woRows.find((w) => w.id === selectedWo.id) ?? selectedWo : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Work Orders & BOMs"
        subtitle="Bill of Materials explosion, component reservation, production recording, and unit costing"
        actions={
          canWriteProduction ? (
            <Button
              variant="primary"
              icon={<Plus className="h-4 w-4" aria-hidden="true" />}
              onClick={() => {
                setModalError(null);
                setCreateOpen(true);
              }}
            >
              New work order
            </Button>
          ) : undefined
        }
      />

      <Panel>
        <Field id="wo-search" label="Filter work orders">
          <TextInput
            id="wo-search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search WO # or finished SKU..."
          />
        </Field>
      </Panel>

      <Tabs.Root defaultValue="work-orders" className="space-y-4">
        <Tabs.List className="flex gap-2 border-b border-border pb-2" aria-label="Manufacturing views">
          <Tabs.Trigger
            value="work-orders"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Work Orders ({woRows.length})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="boms"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Bills of Materials ({bomRows.length})
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="work-orders" className="space-y-6">
          {woQuery.isLoading ? (
            <TableSkeleton rows={5} cols={6} />
          ) : woQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={woQuery.error.code}
              message={woQuery.error.message}
              traceId={woQuery.error.traceId}
              onRetry={() => woQuery.refetch()}
            />
          ) : (
            <DataTable<WorkOrder & Record<string, unknown>>
              ariaLabel="Work orders list"
              data={woRows}
              columns={WO_COLUMNS}
              csvFilename="work-orders.csv"
              onRowClick={(row) => {
                setSelectedWo(row);
                produceForm.setValue("quantity_produced", row.quantity_remaining);
              }}
              emptyTitle="No work orders scheduled"
              emptyDescription="Plan a work order from an active Bill of Materials to assemble finished goods."
              emptyAction={
                canWriteProduction ? (
                  <Button
                    variant="primary"
                    icon={<Factory className="h-4 w-4" aria-hidden="true" />}
                    onClick={() => setCreateOpen(true)}
                  >
                    Create work order
                  </Button>
                ) : undefined
              }
            />
          )}

          {activeWo && (
            <Panel
              title={`${activeWo.work_order_number} — ${activeWo.product_name}`}
              actions={
                canWriteProduction ? (
                  <div className="flex flex-wrap gap-2">
                    {activeWo.status === "planned" && (
                      <Button
                        variant="primary"
                        size="sm"
                        icon={<Play className="h-4 w-4" aria-hidden="true" />}
                        loading={actionMutation.isPending}
                        onClick={() =>
                          actionMutation.mutate({
                            woId: activeWo.id,
                            action: "release",
                            body: { create_shortage_requisition: false },
                          })
                        }
                      >
                        Release & reserve materials
                      </Button>
                    )}
                    {["released", "in_progress"].includes(activeWo.status) &&
                      Number(activeWo.quantity_remaining) > 0 && (
                        <Button
                          variant="primary"
                          size="sm"
                          icon={<Factory className="h-4 w-4" aria-hidden="true" />}
                          onClick={() => {
                            setModalError(null);
                            setProduceKey(crypto.randomUUID());
                            produceForm.setValue("quantity_produced", activeWo.quantity_remaining);
                            setProduceOpen(true);
                          }}
                        >
                          Record production
                        </Button>
                      )}
                    {activeWo.status === "in_progress" && (
                      <Button
                        variant="secondary"
                        size="sm"
                        icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                        onClick={() =>
                          confirmAction({
                            title: `Complete ${activeWo.work_order_number}?`,
                            description: "Closes production and releases any unused component reservations.",
                            confirmLabel: "Complete work order",
                            onConfirm: async () => {
                              await actionMutation.mutateAsync({
                                woId: activeWo.id,
                                action: "complete",
                              });
                            },
                          })
                        }
                      >
                        Complete
                      </Button>
                    )}
                    {["planned", "released", "in_progress"].includes(activeWo.status) && (
                      <Button
                        variant="danger"
                        size="sm"
                        icon={<XCircle className="h-4 w-4" aria-hidden="true" />}
                        onClick={() =>
                          confirmAction({
                            title: `Cancel ${activeWo.work_order_number}?`,
                            description:
                              "Cancelling releases only the unconsumed portion of component reservations.",
                            confirmLabel: "Cancel work order",
                            destructive: true,
                            onConfirm: async () => {
                              await actionMutation.mutateAsync({
                                woId: activeWo.id,
                                action: "cancel",
                                body: { reason: "Cancelled from work order panel" },
                              });
                            },
                          })
                        }
                      >
                        Cancel
                      </Button>
                    )}
                  </div>
                ) : undefined
              }
            >
              <div className="space-y-4">
                <dl className="m-0 grid grid-cols-2 gap-4 sm:grid-cols-4">
                  <div>
                    <dt className="text-xs text-ink-secondary">BOM Version</dt>
                    <dd className="m-0 mt-1 font-mono text-sm">v{activeWo.bom_version}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-ink-secondary">Produced / Planned</dt>
                    <dd className="m-0 mt-1 font-mono text-sm tabular-nums">
                      {formatQuantity(activeWo.quantity_produced)} /{" "}
                      {formatQuantity(activeWo.quantity_planned)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-ink-secondary">Est. Unit Cost</dt>
                    <dd className="m-0 mt-1 font-mono text-sm tabular-nums">
                      {formatMoney(activeWo.estimated_unit_cost, activeWo.currency)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-ink-secondary">Actual Consumed Cost</dt>
                    <dd className="m-0 mt-1 font-mono text-sm font-semibold tabular-nums">
                      {formatMoney(activeWo.total_consumed_cost, activeWo.currency)}
                    </dd>
                  </div>
                </dl>

                <div className="overflow-x-auto rounded-control border border-border">
                  <table className="w-full border-collapse text-sm">
                    <thead className="bg-surface-subtle text-xs text-ink-secondary">
                      <tr>
                        <th className="px-3 py-2 text-start">Component SKU</th>
                        <th className="px-3 py-2 text-start">Description</th>
                        <th className="px-3 py-2 text-end">Required</th>
                        <th className="px-3 py-2 text-end">Reserved</th>
                        <th className="px-3 py-2 text-end">Consumed</th>
                        <th className="px-3 py-2 text-end">Unit Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {activeWo.components.map((comp) => (
                        <tr key={comp.id}>
                          <td className="px-3 py-2 font-mono text-xs">{comp.component_sku}</td>
                          <td className="px-3 py-2">{comp.component_name}</td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatQuantity(comp.quantity_required)}
                          </td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatQuantity(comp.quantity_reserved)}
                          </td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatQuantity(comp.quantity_consumed)}
                          </td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatMoney(comp.unit_cost_snapshot, comp.currency)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <AuditTimeline entries={timelineQuery.data?.results ?? []} />
              </div>
            </Panel>
          )}
        </Tabs.Content>

        <Tabs.Content value="boms">
          {bomQuery.isLoading ? (
            <TableSkeleton rows={4} cols={5} />
          ) : bomQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={bomQuery.error.code}
              message={bomQuery.error.message}
              traceId={bomQuery.error.traceId}
              onRetry={() => bomQuery.refetch()}
            />
          ) : (
            <DataTable<BillOfMaterials & Record<string, unknown>>
              ariaLabel="Bills of Materials"
              data={bomRows}
              columns={BOM_COLUMNS}
              csvFilename="boms.csv"
              emptyTitle="No Bills of Materials defined"
              emptyDescription="Seed demo data or register a BOM version via the API to plan work orders."
            />
          )}
        </Tabs.Content>
      </Tabs.Root>

      <ModalDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="Plan Manufacturing Work Order"
        description="Snapshots the active BOM and prepares material reservations."
      >
        <form
          onSubmit={woForm.handleSubmit((vals) => {
            setModalError(null);
            createWoMutation.mutate(vals);
          })}
          className="space-y-4"
          noValidate
        >
          {modalError && (
            <TraceErrorBanner
              code={modalError.code}
              message={modalError.message}
              traceId={modalError.traceId}
            />
          )}
          <Field
            id="wo-prod"
            label="Finished product"
            required
            error={woForm.formState.errors.product_id?.message}
          >
            <SelectInput id="wo-prod" {...woForm.register("product_id")}>
              <option value="">Select finished product...</option>
              {(productsQuery.data?.results ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            id="wo-wh"
            label="Warehouse"
            required
            error={woForm.formState.errors.warehouse_id?.message}
          >
            <SelectInput id="wo-wh" {...woForm.register("warehouse_id")}>
              <option value="">Select warehouse...</option>
              {(warehousesQuery.data?.results ?? []).map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            id="wo-qty"
            label="Planned quantity"
            required
            error={woForm.formState.errors.quantity_planned?.message}
          >
            <TextInput
              id="wo-qty"
              type="number"
              min="0.01"
              step="0.01"
              {...woForm.register("quantity_planned")}
            />
          </Field>
          <Field id="wo-notes" label="Notes" error={woForm.formState.errors.notes?.message}>
            <TextInput id="wo-notes" placeholder="Batch run notes" {...woForm.register("notes")} />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={createWoMutation.isPending}>
              Create work order
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={produceOpen}
        onOpenChange={setProduceOpen}
        title="Record Production Output"
        description="Consumes reserved components and posts DR Finished Goods / CR Raw Materials."
      >
        <form
          onSubmit={produceForm.handleSubmit((vals) =>
            confirmAction({
              title: `Record ${vals.quantity_produced} produced units?`,
              description: `Atomically consumes reserved raw material stock and receives ${vals.quantity_produced} finished units into inventory.`,
              confirmLabel: "Record production",
              onConfirm: async () => {
                await produceMutation.mutateAsync(vals);
              },
            })
          )}
          className="space-y-4"
          noValidate
        >
          {modalError && (
            <TraceErrorBanner
              code={modalError.code}
              message={modalError.message}
              traceId={modalError.traceId}
            />
          )}
          <Field
            id="prod-qty"
            label="Quantity produced"
            required
            error={produceForm.formState.errors.quantity_produced?.message}
          >
            <TextInput
              id="prod-qty"
              type="number"
              min="0.01"
              step="0.01"
              {...produceForm.register("quantity_produced")}
            />
          </Field>
          <Field id="prod-notes" label="Notes" error={produceForm.formState.errors.notes?.message}>
            <TextInput id="prod-notes" placeholder="Shift QA passed" {...produceForm.register("notes")} />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setProduceOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={produceMutation.isPending}>
              Review & record
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
