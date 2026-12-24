import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { CheckCircle2, ClipboardCheck, FileOutput, PackageCheck, Plus, Send, XCircle } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, apiRequest } from "../api/client";
import type {
  EntityTimelineResponse,
  Paginated,
  Product,
  PurchaseOrder,
  PurchaseRequisition,
  Supplier,
  Warehouse,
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
import { formatDateTime, formatMoney, formatQuantity } from "../lib/format";

const REQ_SEVERITY: Record<string, BadgeSeverity> = {
  draft: "neutral",
  submitted: "warning",
  approved: "info",
  rejected: "danger",
  converted: "success",
};

const PO_SEVERITY: Record<string, BadgeSeverity> = {
  draft: "neutral",
  issued: "info",
  partially_received: "warning",
  received: "success",
  cancelled: "danger",
};

const reqCreateSchema = z.object({
  warehouse_id: z.string().min(1, "Warehouse is required."),
  reason: z.string().trim().min(3, "Reason is required.").max(300),
  product_id: z.string().min(1, "Product is required."),
  quantity: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) > 0, "Quantity must be > 0."),
});

type ReqCreateForm = z.infer<typeof reqCreateSchema>;

const REQ_COLUMNS: ColumnDef<PurchaseRequisition & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "requisition_number",
    header: "Requisition #",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">
        {row.original.requisition_number}
      </span>
    ),
  },
  { accessorKey: "reason", header: "Reason" },
  { accessorKey: "requested_by_username", header: "Requester" },
  {
    accessorKey: "warehouse_code",
    header: "Warehouse",
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.warehouse_code}</span>,
  },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        label={row.original.status === "submitted" ? "Awaiting approval" : row.original.status}
        severity={REQ_SEVERITY[row.original.status] ?? "neutral"}
      />
    ),
  },
  {
    accessorKey: "created_at",
    header: "Created",
    cell: ({ row }) => (
      <span className="text-xs text-ink-secondary">{formatDateTime(row.original.created_at)}</span>
    ),
  },
];

const PO_COLUMNS: ColumnDef<PurchaseOrder & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "po_number",
    header: "PO #",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">{row.original.po_number}</span>
    ),
  },
  { accessorKey: "supplier_name", header: "Supplier" },
  {
    accessorKey: "warehouse_code",
    header: "Warehouse",
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.warehouse_code}</span>,
  },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        label={row.original.status.replace("_", " ")}
        severity={PO_SEVERITY[row.original.status] ?? "neutral"}
      />
    ),
  },
  {
    accessorKey: "total_amount",
    header: "Total",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono font-semibold tabular-nums">
        {formatMoney(row.original.total_amount, row.original.currency)}
      </span>
    ),
  },
];

export default function ProcurementPage() {
  const { user } = useAuth();
  const { pushToast, confirmAction } = useFeedback();
  const queryClient = useQueryClient();

  const [activeTab, setActiveTab] = useState<"requisitions" | "purchase-orders">("requisitions");
  const [search, setSearch] = useState("");
  const [selectedReq, setSelectedReq] = useState<PurchaseRequisition | null>(null);
  const [selectedPo, setSelectedPo] = useState<PurchaseOrder | null>(null);
  const [reqModalOpen, setReqModalOpen] = useState(false);
  const [convertSupplierId, setConvertSupplierId] = useState("");
  const [receiveQuantities, setReceiveQuantities] = useState<Record<string, string>>({});
  const [receiveIdempotencyKey, setReceiveIdempotencyKey] = useState(() => crypto.randomUUID());
  const [formError, setFormError] = useState<ApiError | null>(null);

  const canWriteReq = user
    ? ["procurement", "warehouse", "production", "manager", "admin"].includes(user.role)
    : false;
  const canApproveReq = user ? ["manager", "admin"].includes(user.role) : false;
  const canManagePo = user ? ["procurement", "manager", "admin"].includes(user.role) : false;
  const canReceive = user ? ["warehouse", "manager", "admin"].includes(user.role) : false;

  const reqQuery = useQuery({
    queryKey: ["procurement", "requisitions", search],
    queryFn: () => {
      const qs = new URLSearchParams({ page_size: "50" });
      if (search.trim()) qs.set("search", search.trim());
      return apiRequest<Paginated<PurchaseRequisition>>(
        `/api/v1/procurement/requisitions/?${qs.toString()}`
      );
    },
  });

  const poQuery = useQuery({
    queryKey: ["procurement", "purchase-orders", search],
    queryFn: () => {
      const qs = new URLSearchParams({ page_size: "50" });
      if (search.trim()) qs.set("search", search.trim());
      return apiRequest<Paginated<PurchaseOrder>>(
        `/api/v1/procurement/purchase-orders/?${qs.toString()}`
      );
    },
  });

  const suppliersQuery = useQuery({
    queryKey: ["procurement", "suppliers"],
    queryFn: () => apiRequest<Paginated<Supplier>>("/api/v1/procurement/suppliers/?page_size=50"),
  });

  const warehousesQuery = useQuery({
    queryKey: ["inventory", "warehouses"],
    queryFn: () => apiRequest<Paginated<Warehouse>>("/api/v1/inventory/warehouses/?page_size=50"),
    enabled: reqModalOpen,
  });

  const productsQuery = useQuery({
    queryKey: ["inventory", "products"],
    queryFn: () => apiRequest<Paginated<Product>>("/api/v1/inventory/products/?page_size=100"),
    enabled: reqModalOpen,
  });

  const timelineQuery = useQuery({
    queryKey: ["audit", "timeline", "procurement", selectedReq?.id ?? selectedPo?.id ?? "none"],
    queryFn: () =>
      selectedReq
        ? apiRequest<EntityTimelineResponse>(
            `/api/v1/audit/entity-timeline/?target_type=procurement.PurchaseRequisition&target_id=${selectedReq.id}`
          )
        : apiRequest<EntityTimelineResponse>(
            `/api/v1/audit/entity-timeline/?target_type=procurement.PurchaseOrder&target_id=${selectedPo!.id}`
          ),
    enabled: Boolean(selectedReq || selectedPo),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["procurement"] });
    queryClient.invalidateQueries({ queryKey: ["inventory"] });
    queryClient.invalidateQueries({ queryKey: ["reporting", "dashboard"] });
    queryClient.invalidateQueries({ queryKey: ["audit"] });
  };

  const reqForm = useForm<ReqCreateForm>({
    resolver: zodResolver(reqCreateSchema),
    defaultValues: { warehouse_id: "", reason: "", product_id: "", quantity: "25" },
  });

  const createReqMutation = useMutation({
    mutationFn: (vals: ReqCreateForm) =>
      apiRequest<PurchaseRequisition>("/api/v1/procurement/requisitions/", {
        method: "POST",
        body: {
          warehouse_id: vals.warehouse_id,
          reason: vals.reason,
          notes: "",
          lines: [{ product_id: vals.product_id, quantity: vals.quantity }],
        },
      }),
    onSuccess: (created) => {
      invalidateAll();
      setSelectedReq(created);
      setReqModalOpen(false);
      setFormError(null);
      reqForm.reset();
      pushToast({
        tone: "success",
        title: "Requisition drafted",
        detail: created.requisition_number,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) setFormError(err);
    },
  });

  const reqActionMutation = useMutation({
    mutationFn: async ({
      reqId,
      action,
      body = {},
    }: {
      reqId: string;
      action: "submit" | "approve" | "reject" | "convert";
      body?: unknown;
    }) => {
      return apiRequest<PurchaseRequisition | PurchaseOrder>(
        `/api/v1/procurement/requisitions/${reqId}/${action}/`,
        { method: "POST", body }
      );
    },
    onSuccess: (res, vars) => {
      invalidateAll();
      if (vars.action === "convert") {
        const po = res as PurchaseOrder;
        setSelectedReq(null);
        setSelectedPo(po);
        setActiveTab("purchase-orders");
        pushToast({
          tone: "success",
          title: "Purchase order created",
          detail: po.po_number,
        });
      } else {
        setSelectedReq(res as PurchaseRequisition);
        pushToast({
          tone: "success",
          title: `Requisition ${vars.action} succeeded`,
          detail: (res as PurchaseRequisition).requisition_number,
        });
      }
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const poActionMutation = useMutation({
    mutationFn: ({
      poId,
      action,
      body = {},
    }: {
      poId: string;
      action: "issue" | "cancel";
      body?: unknown;
    }) =>
      apiRequest<PurchaseOrder>(`/api/v1/procurement/purchase-orders/${poId}/${action}/`, {
        method: "POST",
        body,
      }),
    onSuccess: (po, vars) => {
      invalidateAll();
      setSelectedPo(po);
      pushToast({
        tone: "success",
        title: `Purchase order ${vars.action}d`,
        detail: po.po_number,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const receiveMutation = useMutation({
    mutationFn: (po: PurchaseOrder) => {
      const lines = po.lines
        .map((ln) => ({
          po_line_id: ln.id,
          quantity_received: receiveQuantities[ln.id] ?? ln.quantity_remaining,
        }))
        .filter((ln) => Number(ln.quantity_received) > 0);
      return apiRequest<unknown>(`/api/v1/procurement/purchase-orders/${po.id}/receive/`, {
        method: "POST",
        headers: { "Idempotency-Key": receiveIdempotencyKey },
        body: { notes: "Received via procurement workbench", lines },
      });
    },
    onSuccess: () => {
      invalidateAll();
      setReceiveIdempotencyKey(crypto.randomUUID());
      setSelectedPo(null);
      pushToast({
        tone: "success",
        title: "Goods receipt recorded",
        detail: "Raw inventory debited and GRNI credited in the same transaction.",
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const reqRows = (reqQuery.data?.results ?? []) as (PurchaseRequisition &
    Record<string, unknown>)[];
  const poRows = (poQuery.data?.results ?? []) as (PurchaseOrder & Record<string, unknown>)[];

  const activeReq =
    selectedReq ? reqRows.find((r) => r.id === selectedReq.id) ?? selectedReq : null;
  const activePo = selectedPo ? poRows.find((p) => p.id === selectedPo.id) ?? selectedPo : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Procurement & Approvals"
        subtitle="Purchase requisitions (separation of duties), purchase orders, and goods receipts"
        actions={
          canWriteReq ? (
            <Button
              variant="primary"
              icon={<Plus className="h-4 w-4" aria-hidden="true" />}
              onClick={() => {
                setFormError(null);
                setReqModalOpen(true);
              }}
            >
              New requisition
            </Button>
          ) : undefined
        }
      />

      <Panel>
        <Field id="proc-search" label="Filter requisitions and purchase orders">
          <TextInput
            id="proc-search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search PR number, PO number, reason, or supplier..."
          />
        </Field>
      </Panel>

      <Tabs.Root
        value={activeTab}
        onValueChange={(v) => setActiveTab(v as "requisitions" | "purchase-orders")}
        className="space-y-4"
      >
        <Tabs.List className="flex gap-2 border-b border-border pb-2" aria-label="Procurement views">
          <Tabs.Trigger
            value="requisitions"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Requisitions ({reqRows.length})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="purchase-orders"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Purchase Orders ({poRows.length})
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="requisitions" className="space-y-6">
          {reqQuery.isLoading ? (
            <TableSkeleton rows={5} cols={6} />
          ) : reqQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={reqQuery.error.code}
              message={reqQuery.error.message}
              traceId={reqQuery.error.traceId}
              onRetry={() => reqQuery.refetch()}
            />
          ) : (
            <DataTable<PurchaseRequisition & Record<string, unknown>>
              ariaLabel="Purchase requisitions list"
              data={reqRows}
              columns={REQ_COLUMNS}
              csvFilename="requisitions.csv"
              onRowClick={(row) => {
                setSelectedPo(null);
                setSelectedReq(row);
              }}
              emptyTitle="No purchase requisitions"
              emptyDescription="Create a requisition when raw materials drop below reorder level."
              emptyAction={
                canWriteReq ? (
                  <Button
                    variant="primary"
                    icon={<ClipboardCheck className="h-4 w-4" aria-hidden="true" />}
                    onClick={() => setReqModalOpen(true)}
                  >
                    Create requisition
                  </Button>
                ) : undefined
              }
            />
          )}

          {activeReq && (
            <Panel
              title={`${activeReq.requisition_number} — Approval & Conversion`}
              actions={
                <div className="flex flex-wrap items-center gap-2">
                  {activeReq.status === "draft" && canWriteReq && (
                    <Button
                      variant="primary"
                      size="sm"
                      icon={<Send className="h-4 w-4" aria-hidden="true" />}
                      loading={reqActionMutation.isPending}
                      onClick={() =>
                        reqActionMutation.mutate({ reqId: activeReq.id, action: "submit" })
                      }
                    >
                      Submit for approval
                    </Button>
                  )}

                  {activeReq.status === "submitted" &&
                    canApproveReq &&
                    user?.id !== activeReq.requested_by && (
                      <>
                        <Button
                          variant="primary"
                          size="sm"
                          icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                          onClick={() =>
                            confirmAction({
                              title: `Approve ${activeReq.requisition_number}?`,
                              description:
                                "Approving authorizes procurement to issue a purchase order for these materials.",
                              confirmLabel: "Approve requisition",
                              onConfirm: async () => {
                                await reqActionMutation.mutateAsync({
                                  reqId: activeReq.id,
                                  action: "approve",
                                });
                              },
                            })
                          }
                        >
                          Approve
                        </Button>
                        <Button
                          variant="danger"
                          size="sm"
                          icon={<XCircle className="h-4 w-4" aria-hidden="true" />}
                          onClick={() =>
                            confirmAction({
                              title: `Reject ${activeReq.requisition_number}?`,
                              description: "Rejecting closes this requisition without ordering.",
                              confirmLabel: "Reject requisition",
                              destructive: true,
                              onConfirm: async () => {
                                await reqActionMutation.mutateAsync({
                                  reqId: activeReq.id,
                                  action: "reject",
                                  body: { reason: "Rejected during management review" },
                                });
                              },
                            })
                          }
                        >
                          Reject
                        </Button>
                      </>
                    )}

                  {activeReq.status === "submitted" && user?.id === activeReq.requested_by && (
                    <StatusBadge
                      label="Separation of duties: requester cannot approve"
                      severity="warning"
                    />
                  )}
                </div>
              }
            >
              <div className="space-y-4">
                <p className="m-0 text-sm text-ink-secondary">
                  Requested by <strong className="text-ink">{activeReq.requested_by_username}</strong> —{" "}
                  {activeReq.reason}
                </p>
                <div className="overflow-x-auto rounded-control border border-border">
                  <table className="w-full border-collapse text-sm">
                    <thead className="bg-surface-subtle text-xs text-ink-secondary">
                      <tr>
                        <th className="px-3 py-2 text-start">SKU</th>
                        <th className="px-3 py-2 text-start">Product</th>
                        <th className="px-3 py-2 text-end">Quantity</th>
                        <th className="px-3 py-2 text-end">Est. Unit Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {activeReq.lines.map((ln) => (
                        <tr key={ln.id}>
                          <td className="px-3 py-2 font-mono text-xs">{ln.product_sku}</td>
                          <td className="px-3 py-2">{ln.product_name}</td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatQuantity(ln.quantity)}
                          </td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatMoney(ln.estimated_unit_cost)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {activeReq.status === "approved" && canManagePo && (
                  <div className="flex flex-wrap items-end gap-3 rounded-control border border-border bg-canvas p-3">
                    <div className="min-w-60 flex-1">
                      <Field id="convert-supplier" label="Convert approved requisition to PO">
                        <SelectInput
                          id="convert-supplier"
                          value={convertSupplierId}
                          onChange={(e) => setConvertSupplierId(e.target.value)}
                        >
                          <option value="">Select supplier...</option>
                          {(suppliersQuery.data?.results ?? []).map((sup) => (
                            <option key={sup.id} value={sup.id}>
                              {sup.code} — {sup.name}
                            </option>
                          ))}
                        </SelectInput>
                      </Field>
                    </div>
                    <Button
                      variant="primary"
                      icon={<FileOutput className="h-4 w-4" aria-hidden="true" />}
                      disabled={!convertSupplierId}
                      loading={reqActionMutation.isPending}
                      onClick={() =>
                        reqActionMutation.mutate({
                          reqId: activeReq.id,
                          action: "convert",
                          body: { supplier_id: convertSupplierId, notes: "" },
                        })
                      }
                    >
                      Convert to PO
                    </Button>
                  </div>
                )}

                <AuditTimeline entries={timelineQuery.data?.results ?? []} />
              </div>
            </Panel>
          )}
        </Tabs.Content>

        <Tabs.Content value="purchase-orders" className="space-y-6">
          {poQuery.isLoading ? (
            <TableSkeleton rows={5} cols={5} />
          ) : poQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={poQuery.error.code}
              message={poQuery.error.message}
              traceId={poQuery.error.traceId}
              onRetry={() => poQuery.refetch()}
            />
          ) : (
            <DataTable<PurchaseOrder & Record<string, unknown>>
              ariaLabel="Purchase orders list"
              data={poRows}
              columns={PO_COLUMNS}
              csvFilename="purchase-orders.csv"
              onRowClick={(row) => {
                setSelectedReq(null);
                setSelectedPo(row);
                setReceiveIdempotencyKey(crypto.randomUUID());
                const defaults: Record<string, string> = {};
                row.lines.forEach((l) => {
                  defaults[l.id] = l.quantity_remaining;
                });
                setReceiveQuantities(defaults);
              }}
              emptyTitle="No purchase orders yet"
              emptyDescription="Approve a requisition and convert it to a purchase order."
            />
          )}

          {activePo && (
            <Panel
              title={`${activePo.po_number} — ${activePo.supplier_name}`}
              actions={
                <div className="flex flex-wrap gap-2">
                  {activePo.status === "draft" && canManagePo && (
                    <>
                      {user?.id !== activePo.created_by ? (
                        <Button
                          variant="primary"
                          size="sm"
                          onClick={() =>
                            confirmAction({
                              title: `Issue ${activePo.po_number}?`,
                              description: `Locks unit cost snapshots and sends PO (${formatMoney(activePo.total_amount, activePo.currency)}) to ${activePo.supplier_name}.`,
                              confirmLabel: "Issue PO",
                              onConfirm: async () => {
                                await poActionMutation.mutateAsync({
                                  poId: activePo.id,
                                  action: "issue",
                                });
                              },
                            })
                          }
                        >
                          Issue PO
                        </Button>
                      ) : (
                        <StatusBadge
                          label="Separation of duties: creator cannot issue"
                          severity="warning"
                        />
                      )}
                      <Button
                        variant="danger"
                        size="sm"
                        onClick={() =>
                          confirmAction({
                            title: `Cancel ${activePo.po_number}?`,
                            description: "Cancelling permanently closes this draft purchase order.",
                            confirmLabel: "Cancel PO",
                            destructive: true,
                            onConfirm: async () => {
                              await poActionMutation.mutateAsync({
                                poId: activePo.id,
                                action: "cancel",
                              });
                            },
                          })
                        }
                      >
                        Cancel PO
                      </Button>
                    </>
                  )}
                  {["issued", "partially_received"].includes(activePo.status) && canReceive && (
                    <Button
                      variant="primary"
                      size="sm"
                      icon={<PackageCheck className="h-4 w-4" aria-hidden="true" />}
                      loading={receiveMutation.isPending}
                      onClick={() =>
                        confirmAction({
                          title: `Record goods receipt on ${activePo.po_number}?`,
                          description:
                            "Updates warehouse inventory and posts DR Raw Material Inventory / CR GRNI.",
                          confirmLabel: "Confirm receipt",
                          onConfirm: async () => {
                            await receiveMutation.mutateAsync(activePo);
                          },
                        })
                      }
                    >
                      Receive goods
                    </Button>
                  )}
                </div>
              }
            >
              <div className="space-y-4">
                <div className="overflow-x-auto rounded-control border border-border">
                  <table className="w-full border-collapse text-sm">
                    <thead className="bg-surface-subtle text-xs text-ink-secondary">
                      <tr>
                        <th className="px-3 py-2 text-start">SKU</th>
                        <th className="px-3 py-2 text-start">Product</th>
                        <th className="px-3 py-2 text-end">Ordered</th>
                        <th className="px-3 py-2 text-end">Received</th>
                        <th className="px-3 py-2 text-end">Remaining</th>
                        <th className="px-3 py-2 text-end">Receive Qty</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {activePo.lines.map((ln) => (
                        <tr key={ln.id}>
                          <td className="px-3 py-2 font-mono text-xs">{ln.product_sku}</td>
                          <td className="px-3 py-2">{ln.product_name}</td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatQuantity(ln.quantity_ordered)}
                          </td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatQuantity(ln.quantity_received)}
                          </td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatQuantity(ln.quantity_remaining)}
                          </td>
                          <td className="px-3 py-2 text-end">
                            <input
                              type="number"
                              min="0"
                              max={ln.quantity_remaining}
                              step="0.01"
                              aria-label={`Receive quantity for ${ln.product_sku}`}
                              value={receiveQuantities[ln.id] ?? ln.quantity_remaining}
                              disabled={!["issued", "partially_received"].includes(activePo.status)}
                              onChange={(e) =>
                                setReceiveQuantities((prev) => ({
                                  ...prev,
                                  [ln.id]: e.target.value,
                                }))
                              }
                              className="w-24 rounded-control border border-border-control bg-surface px-2 py-1 text-end font-mono text-xs text-ink"
                            />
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
      </Tabs.Root>

      <ModalDialog
        open={reqModalOpen}
        onOpenChange={setReqModalOpen}
        title="New Purchase Requisition"
        description="Requests replenishment materials; manager approval follows separation of duties."
      >
        <form
          onSubmit={reqForm.handleSubmit((vals) => {
            setFormError(null);
            createReqMutation.mutate(vals);
          })}
          className="space-y-4"
          noValidate
        >
          {formError && (
            <TraceErrorBanner
              code={formError.code}
              message={formError.message}
              traceId={formError.traceId}
            />
          )}
          <Field
            id="req-wh"
            label="Warehouse"
            required
            error={reqForm.formState.errors.warehouse_id?.message}
          >
            <SelectInput id="req-wh" {...reqForm.register("warehouse_id")}>
              <option value="">Select warehouse...</option>
              {(warehousesQuery.data?.results ?? []).map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            id="req-prod"
            label="Material SKU"
            required
            error={reqForm.formState.errors.product_id?.message}
          >
            <SelectInput id="req-prod" {...reqForm.register("product_id")}>
              <option value="">Select material...</option>
              {(productsQuery.data?.results ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            id="req-qty"
            label="Quantity"
            required
            error={reqForm.formState.errors.quantity?.message}
          >
            <TextInput
              id="req-qty"
              type="number"
              step="0.01"
              min="0.01"
              {...reqForm.register("quantity")}
            />
          </Field>
          <Field
            id="req-reason"
            label="Justification"
            required
            error={reqForm.formState.errors.reason?.message}
          >
            <TextInput
              id="req-reason"
              placeholder="e.g. Replenish oak plank safety stock"
              {...reqForm.register("reason")}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setReqModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={createReqMutation.isPending}>
              Create draft requisition
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
