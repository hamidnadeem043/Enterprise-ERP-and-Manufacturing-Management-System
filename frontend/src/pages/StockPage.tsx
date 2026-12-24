import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Boxes, Plus, SlidersHorizontal } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, apiRequest } from "../api/client";
import type {
  InventoryTransaction,
  Paginated,
  Product,
  StockBalance,
  Warehouse,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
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
import { StatusBadge } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";
import { formatDateTime, formatMoney, formatQuantity } from "../lib/format";

const adjustmentSchema = z.object({
  product_id: z.string().min(1, "Product is required."),
  warehouse_id: z.string().min(1, "Warehouse is required."),
  quantity_delta: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) !== 0, "Delta cannot be zero."),
  notes: z.string().trim().min(3, "Adjustment reason is required.").max(300),
});

type AdjustmentForm = z.infer<typeof adjustmentSchema>;

const receiptSchema = z.object({
  product_id: z.string().min(1, "Product is required."),
  warehouse_id: z.string().min(1, "Warehouse is required."),
  quantity: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) > 0, "Quantity must be > 0."),
  unit_cost: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) >= 0, "Unit cost must be >= 0."),
  notes: z.string().trim().max(300).optional(),
});

type ReceiptForm = z.infer<typeof receiptSchema>;

const BALANCE_COLUMNS: ColumnDef<StockBalance & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "product_sku",
    header: "SKU",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">{row.original.product_sku}</span>
    ),
  },
  { accessorKey: "product_name", header: "Product" },
  {
    accessorKey: "warehouse_code",
    header: "Warehouse",
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.warehouse_code}</span>,
  },
  {
    accessorKey: "quantity_on_hand",
    header: "On Hand",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatQuantity(row.original.quantity_on_hand)}</span>
    ),
  },
  {
    accessorKey: "quantity_reserved",
    header: "Reserved",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatQuantity(row.original.quantity_reserved)}</span>
    ),
  },
  {
    accessorKey: "quantity_available",
    header: "Available",
    meta: { align: "right" },
    cell: ({ row }) => {
      const avail = Number(row.original.quantity_available);
      return (
        <div className="flex items-center justify-end gap-2">
          <span className="font-mono font-semibold tabular-nums">
            {formatQuantity(row.original.quantity_available)}
          </span>
          {avail <= 0 && <StatusBadge label="Shortage" severity="danger" />}
        </div>
      );
    },
  },
  {
    accessorKey: "average_unit_cost",
    header: "Avg Cost",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatMoney(row.original.average_unit_cost)}</span>
    ),
  },
  {
    accessorKey: "inventory_value",
    header: "Stock Value",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono font-semibold tabular-nums">
        {formatMoney(row.original.inventory_value)}
      </span>
    ),
  },
];

const TX_COLUMNS: ColumnDef<InventoryTransaction & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "created_at",
    header: "Recorded",
    cell: ({ row }) => (
      <span className="text-xs text-ink-secondary">{formatDateTime(row.original.created_at)}</span>
    ),
  },
  {
    accessorKey: "product_sku",
    header: "SKU",
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.product_sku}</span>,
  },
  {
    accessorKey: "transaction_type",
    header: "Type",
    cell: ({ row }) => <StatusBadge label={row.original.transaction_type} severity="info" />,
  },
  {
    accessorKey: "quantity_delta",
    header: "Qty Delta",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatQuantity(row.original.quantity_delta)}</span>
    ),
  },
  {
    accessorKey: "reserved_delta",
    header: "Reserved Delta",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatQuantity(row.original.reserved_delta)}</span>
    ),
  },
  {
    accessorKey: "total_cost",
    header: "Total Cost",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">
        {formatMoney(row.original.total_cost, row.original.currency)}
      </span>
    ),
  },
  {
    accessorKey: "reference_type",
    header: "Reference",
    cell: ({ row }) => (
      <span className="font-mono text-xs text-ink-secondary">
        {row.original.reference_type || "manual"}
      </span>
    ),
  },
];

const PRODUCT_COLUMNS: ColumnDef<Product & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "sku",
    header: "SKU",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">{row.original.sku}</span>
    ),
  },
  { accessorKey: "name", header: "Product Name" },
  {
    accessorKey: "product_type",
    header: "Category",
    cell: ({ row }) => <StatusBadge label={row.original.product_type} severity="neutral" />,
  },
  { accessorKey: "unit_of_measure", header: "UoM" },
  {
    accessorKey: "unit_cost",
    header: "Std Cost",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">
        {formatMoney(row.original.unit_cost, row.original.currency)}
      </span>
    ),
  },
  {
    accessorKey: "unit_price",
    header: "List Price",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">
        {formatMoney(row.original.unit_price, row.original.currency)}
      </span>
    ),
  },
  {
    accessorKey: "reorder_level",
    header: "Reorder Level",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">{formatQuantity(row.original.reorder_level)}</span>
    ),
  },
];

export default function StockPage() {
  const { user } = useAuth();
  const { pushToast, confirmAction } = useFeedback();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [belowReorderOnly, setBelowReorderOnly] = useState(false);
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [receiptOpen, setReceiptOpen] = useState(false);
  const [modalError, setModalError] = useState<ApiError | null>(null);

  const canWriteStock = user
    ? ["warehouse", "manager", "admin"].includes(user.role)
    : false;

  const stockQuery = useQuery({
    queryKey: ["inventory", "stock", search, belowReorderOnly],
    queryFn: () => {
      const qs = new URLSearchParams({ page_size: "100" });
      if (search.trim()) qs.set("search", search.trim());
      if (belowReorderOnly) qs.set("below_reorder", "true");
      return apiRequest<Paginated<StockBalance>>(`/api/v1/inventory/stock/?${qs.toString()}`);
    },
  });

  const txQuery = useQuery({
    queryKey: ["inventory", "transactions"],
    queryFn: () =>
      apiRequest<Paginated<InventoryTransaction>>("/api/v1/inventory/transactions/?page_size=50"),
  });

  const productsQuery = useQuery({
    queryKey: ["inventory", "products", search],
    queryFn: () => {
      const qs = new URLSearchParams({ page_size: "100" });
      if (search.trim()) qs.set("search", search.trim());
      return apiRequest<Paginated<Product>>(`/api/v1/inventory/products/?${qs.toString()}`);
    },
  });

  const warehousesQuery = useQuery({
    queryKey: ["inventory", "warehouses"],
    queryFn: () => apiRequest<Paginated<Warehouse>>("/api/v1/inventory/warehouses/?page_size=50"),
    enabled: adjustOpen || receiptOpen,
  });

  const adjustForm = useForm<AdjustmentForm>({
    resolver: zodResolver(adjustmentSchema),
    defaultValues: { product_id: "", warehouse_id: "", quantity_delta: "1", notes: "" },
  });

  const receiptForm = useForm<ReceiptForm>({
    resolver: zodResolver(receiptSchema),
    defaultValues: { product_id: "", warehouse_id: "", quantity: "1", unit_cost: "0.00", notes: "" },
  });

  const invalidateInventory = () => {
    queryClient.invalidateQueries({ queryKey: ["inventory"] });
    queryClient.invalidateQueries({ queryKey: ["reporting", "dashboard"] });
  };

  const adjustMutation = useMutation({
    mutationFn: (values: AdjustmentForm) =>
      apiRequest("/api/v1/inventory/adjustments/", { method: "POST", body: values }),
    onSuccess: () => {
      invalidateInventory();
      pushToast({
        tone: "success",
        title: "Stock adjustment posted",
        detail: "Inventory ledger and GL inventory adjustment account updated atomically.",
      });
      adjustForm.reset();
      setModalError(null);
      setAdjustOpen(false);
    },
    onError: (err) => {
      if (err instanceof ApiError) setModalError(err);
    },
  });

  const receiptMutation = useMutation({
    mutationFn: (values: ReceiptForm) =>
      apiRequest("/api/v1/inventory/receipts/", { method: "POST", body: values }),
    onSuccess: () => {
      invalidateInventory();
      pushToast({
        tone: "success",
        title: "Opening/manual stock receipt posted",
        detail: "Inventory balance, average cost, and GL updated.",
      });
      receiptForm.reset();
      setModalError(null);
      setReceiptOpen(false);
    },
    onError: (err) => {
      if (err instanceof ApiError) setModalError(err);
    },
  });

  const balanceRows = (stockQuery.data?.results ?? []) as (StockBalance & Record<string, unknown>)[];
  const txRows = (txQuery.data?.results ?? []) as (InventoryTransaction & Record<string, unknown>)[];
  const productRows = (productsQuery.data?.results ?? []) as (Product & Record<string, unknown>)[];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Inventory & Stock"
        subtitle="Real-time warehouse stock levels, moving-average valuation, and append-only ledger"
        actions={
          canWriteStock ? (
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                icon={<SlidersHorizontal className="h-4 w-4" aria-hidden="true" />}
                onClick={() => {
                  setModalError(null);
                  setAdjustOpen(true);
                }}
              >
                Post adjustment
              </Button>
              <Button
                variant="primary"
                icon={<Plus className="h-4 w-4" aria-hidden="true" />}
                onClick={() => {
                  setModalError(null);
                  setReceiptOpen(true);
                }}
              >
                Direct receipt
              </Button>
            </div>
          ) : undefined
        }
      />

      <Panel>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-56 flex-1">
            <Field id="stock-search" label="Filter by SKU or product name">
              <TextInput
                id="stock-search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="e.g. OAK-PLANK-8FT"
              />
            </Field>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-control border border-border bg-canvas px-3 py-2 text-sm text-ink">
            <input
              type="checkbox"
              checked={belowReorderOnly}
              onChange={(e) => setBelowReorderOnly(e.target.checked)}
              className="h-4 w-4 accent-primary"
            />
            <span>Below reorder level only</span>
          </label>
        </div>
      </Panel>

      <Tabs.Root defaultValue="balances" className="space-y-4">
        <Tabs.List className="flex gap-2 border-b border-border pb-2" aria-label="Inventory views">
          <Tabs.Trigger
            value="balances"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Stock Balances ({balanceRows.length})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="ledger"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Append-Only Ledger ({txRows.length})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="catalog"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Products ({productRows.length})
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="balances">
          {stockQuery.isLoading ? (
            <TableSkeleton rows={5} cols={7} />
          ) : stockQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={stockQuery.error.code}
              message={stockQuery.error.message}
              traceId={stockQuery.error.traceId}
              onRetry={() => stockQuery.refetch()}
            />
          ) : (
            <DataTable<StockBalance & Record<string, unknown>>
              ariaLabel="Stock balances"
              data={balanceRows}
              columns={BALANCE_COLUMNS}
              csvFilename="stock-balances.csv"
              emptyTitle="No stock balances found"
              emptyDescription="Record a direct receipt or receive a purchase order to populate warehouse stock."
              emptyAction={
                canWriteStock ? (
                  <Button
                    variant="primary"
                    icon={<Boxes className="h-4 w-4" aria-hidden="true" />}
                    onClick={() => setReceiptOpen(true)}
                  >
                    Record direct receipt
                  </Button>
                ) : undefined
              }
            />
          )}
        </Tabs.Content>

        <Tabs.Content value="ledger">
          {txQuery.isLoading ? (
            <TableSkeleton rows={5} cols={6} />
          ) : txQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={txQuery.error.code}
              message={txQuery.error.message}
              traceId={txQuery.error.traceId}
              onRetry={() => txQuery.refetch()}
            />
          ) : (
            <DataTable<InventoryTransaction & Record<string, unknown>>
              ariaLabel="Inventory ledger transactions"
              data={txRows}
              columns={TX_COLUMNS}
              csvFilename="inventory-ledger.csv"
              emptyTitle="No inventory ledger transactions"
              emptyDescription="Every stock receipt, reservation, issue, and adjustment writes an immutable row here."
            />
          )}
        </Tabs.Content>

        <Tabs.Content value="catalog">
          {productsQuery.isLoading ? (
            <TableSkeleton rows={5} cols={6} />
          ) : productsQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={productsQuery.error.code}
              message={productsQuery.error.message}
              traceId={productsQuery.error.traceId}
              onRetry={() => productsQuery.refetch()}
            />
          ) : (
            <DataTable<Product & Record<string, unknown>>
              ariaLabel="Product catalog"
              data={productRows}
              columns={PRODUCT_COLUMNS}
              csvFilename="products.csv"
              emptyTitle="No products found"
              emptyDescription="No SKUs match the current search filter."
            />
          )}
        </Tabs.Content>
      </Tabs.Root>

      <ModalDialog
        open={adjustOpen}
        onOpenChange={setAdjustOpen}
        title="Post Cycle-Count Stock Adjustment"
        description="Updates inventory ledger and posts GL account 5100 (Inventory Adjustment)."
      >
        <form
          onSubmit={adjustForm.handleSubmit((values) =>
            confirmAction({
              title: "Confirm financial stock adjustment?",
              description: `Adjust quantity by ${values.quantity_delta} and post accounting entry.`,
              confirmLabel: "Post adjustment",
              destructive: Number(values.quantity_delta) < 0,
              onConfirm: async () => {
                await adjustMutation.mutateAsync(values);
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
            id="adj-prod"
            label="Product"
            required
            error={adjustForm.formState.errors.product_id?.message}
          >
            <SelectInput id="adj-prod" {...adjustForm.register("product_id")}>
              <option value="">Select product...</option>
              {(productsQuery.data?.results ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            id="adj-wh"
            label="Warehouse"
            required
            error={adjustForm.formState.errors.warehouse_id?.message}
          >
            <SelectInput id="adj-wh" {...adjustForm.register("warehouse_id")}>
              <option value="">Select warehouse...</option>
              {(warehousesQuery.data?.results ?? []).map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            id="adj-delta"
            label="Quantity delta (negative for shrinkage)"
            required
            error={adjustForm.formState.errors.quantity_delta?.message}
          >
            <TextInput
              id="adj-delta"
              type="number"
              step="0.01"
              {...adjustForm.register("quantity_delta")}
            />
          </Field>
          <Field
            id="adj-notes"
            label="Audit reason"
            required
            error={adjustForm.formState.errors.notes?.message}
          >
            <TextInput
              id="adj-notes"
              placeholder="e.g. Monthly cycle count variance"
              {...adjustForm.register("notes")}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setAdjustOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={adjustMutation.isPending}>
              Review & post
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={receiptOpen}
        onOpenChange={setReceiptOpen}
        title="Direct Opening / Manual Receipt"
        description="Posts DR Inventory / CR 3000 Opening Balance Equity in the same transaction."
      >
        <form
          onSubmit={receiptForm.handleSubmit((values) =>
            confirmAction({
              title: "Confirm direct stock receipt?",
              description: `Receive ${values.quantity} units at ${formatMoney(values.unit_cost)}/unit and post to GL.`,
              confirmLabel: "Post receipt",
              onConfirm: async () => {
                await receiptMutation.mutateAsync(values);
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
            id="rec-prod"
            label="Product"
            required
            error={receiptForm.formState.errors.product_id?.message}
          >
            <SelectInput id="rec-prod" {...receiptForm.register("product_id")}>
              <option value="">Select product...</option>
              {(productsQuery.data?.results ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field
            id="rec-wh"
            label="Warehouse"
            required
            error={receiptForm.formState.errors.warehouse_id?.message}
          >
            <SelectInput id="rec-wh" {...receiptForm.register("warehouse_id")}>
              <option value="">Select warehouse...</option>
              {(warehousesQuery.data?.results ?? []).map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </SelectInput>
          </Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field
              id="rec-qty"
              label="Quantity"
              required
              error={receiptForm.formState.errors.quantity?.message}
            >
              <TextInput
                id="rec-qty"
                type="number"
                step="0.01"
                min="0.01"
                {...receiptForm.register("quantity")}
              />
            </Field>
            <Field
              id="rec-cost"
              label="Unit cost"
              required
              error={receiptForm.formState.errors.unit_cost?.message}
            >
              <TextInput
                id="rec-cost"
                type="number"
                step="0.01"
                min="0"
                {...receiptForm.register("unit_cost")}
              />
            </Field>
          </div>
          <Field id="rec-notes" label="Notes" error={receiptForm.formState.errors.notes?.message}>
            <TextInput
              id="rec-notes"
              placeholder="Opening balance verification"
              {...receiptForm.register("notes")}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setReceiptOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={receiptMutation.isPending}>
              Review & receive
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
