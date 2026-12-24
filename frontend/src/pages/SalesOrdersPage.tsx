import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus, ShoppingCart, Trash2 } from "lucide-react";
import { useFieldArray, useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";
import { ApiError, apiRequest } from "../api/client";
import type {
  Customer,
  Paginated,
  Product,
  SalesOrder,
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
import { StatusBadge, type BadgeSeverity } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";
import { formatDateTime, formatMoney } from "../lib/format";

const ORDER_STATUS_SEVERITY: Record<string, BadgeSeverity> = {
  draft: "neutral",
  reserved: "info",
  dispatched: "success",
  cancelled: "danger",
};

const orderLineSchema = z.object({
  product_id: z.string().min(1, "Product is required."),
  quantity: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) > 0, "Quantity must be > 0."),
});

const createOrderSchema = z.object({
  customer_id: z.string().min(1, "Customer is required."),
  warehouse_id: z.string().min(1, "Warehouse is required."),
  notes: z.string().max(500).optional(),
  lines: z.array(orderLineSchema).min(1, "Add at least one order line."),
});

type CreateOrderForm = z.infer<typeof createOrderSchema>;

const ORDER_COLUMNS: ColumnDef<SalesOrder & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "order_number",
    header: "Order #",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">
        {row.original.order_number}
      </span>
    ),
  },
  { accessorKey: "customer_name", header: "Customer" },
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
        label={row.original.status}
        severity={ORDER_STATUS_SEVERITY[row.original.status] ?? "neutral"}
      />
    ),
  },
  {
    accessorKey: "total_amount",
    header: "Total",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums text-ink">
        {formatMoney(row.original.total_amount, row.original.currency)}
      </span>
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

export default function SalesOrdersPage() {
  const { user } = useAuth();
  const { pushToast } = useFeedback();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState("");
  const [searchFilter, setSearchFilter] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [formError, setFormError] = useState<ApiError | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID());

  const canCreate = user ? ["sales", "manager", "admin"].includes(user.role) : false;

  const ordersQuery = useQuery({
    queryKey: ["sales", "orders", statusFilter, searchFilter],
    queryFn: () => {
      const qs = new URLSearchParams({ page_size: "50" });
      if (statusFilter) qs.set("status", statusFilter);
      if (searchFilter.trim()) qs.set("search", searchFilter.trim());
      return apiRequest<Paginated<SalesOrder>>(`/api/v1/sales/orders/?${qs.toString()}`);
    },
  });

  const customersQuery = useQuery({
    queryKey: ["sales", "customers"],
    queryFn: () => apiRequest<Paginated<Customer>>("/api/v1/sales/customers/?page_size=100"),
    enabled: modalOpen,
  });

  const warehousesQuery = useQuery({
    queryKey: ["inventory", "warehouses"],
    queryFn: () => apiRequest<Paginated<Warehouse>>("/api/v1/inventory/warehouses/?page_size=50"),
    enabled: modalOpen,
  });

  const productsQuery = useQuery({
    queryKey: ["inventory", "products"],
    queryFn: () => apiRequest<Paginated<Product>>("/api/v1/inventory/products/?page_size=100"),
    enabled: modalOpen,
  });

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CreateOrderForm>({
    resolver: zodResolver(createOrderSchema),
    defaultValues: {
      customer_id: "",
      warehouse_id: "",
      notes: "",
      lines: [{ product_id: "", quantity: "1" }],
    },
  });

  const { fields, append, remove } = useFieldArray({ control, name: "lines" });

  const createMutation = useMutation({
    mutationFn: (values: CreateOrderForm) =>
      apiRequest<SalesOrder>("/api/v1/sales/orders/", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: {
          customer_id: values.customer_id,
          warehouse_id: values.warehouse_id,
          auto_reserve: true,
          notes: values.notes ?? "",
          lines: values.lines,
        },
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["sales", "orders"] });
      queryClient.invalidateQueries({ queryKey: ["reporting", "dashboard"] });
      pushToast({
        tone: "success",
        title: "Sales order reserved",
        detail: `${created.order_number} (${formatMoney(created.total_amount, created.currency)})`,
      });
      setModalOpen(false);
      setFormError(null);
      reset();
      navigate(`/sales/orders/${created.id}`);
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setFormError(err);
      }
    },
  });

  const openModal = () => {
    setFormError(null);
    setIdempotencyKey(crypto.randomUUID());
    setModalOpen(true);
  };

  const rows = (ordersQuery.data?.results ?? []) as (SalesOrder & Record<string, unknown>)[];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Sales Orders"
        subtitle="Customer demand, atomic stock reservation, dispatch, and lifecycle tracking"
        actions={
          canCreate ? (
            <Button
              variant="primary"
              icon={<Plus className="h-4 w-4" aria-hidden="true" />}
              onClick={openModal}
            >
              New sales order
            </Button>
          ) : undefined
        }
      />

      <Panel>
        <div className="flex flex-wrap items-end gap-4">
          <div className="min-w-48 flex-1">
            <Field id="orders-search" label="Filter by order or customer">
              <TextInput
                id="orders-search"
                value={searchFilter}
                onChange={(e) => setSearchFilter(e.target.value)}
                placeholder="Search SO number or customer name..."
              />
            </Field>
          </div>
          <div className="w-48">
            <Field id="orders-status" label="Order status">
              <SelectInput
                id="orders-status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">All statuses</option>
                <option value="draft">Draft</option>
                <option value="reserved">Reserved</option>
                <option value="dispatched">Dispatched</option>
                <option value="cancelled">Cancelled</option>
              </SelectInput>
            </Field>
          </div>
        </div>
      </Panel>

      {ordersQuery.isLoading ? (
        <TableSkeleton rows={5} cols={6} />
      ) : ordersQuery.error instanceof ApiError ? (
        <TraceErrorBanner
          code={ordersQuery.error.code}
          message={ordersQuery.error.message}
          traceId={ordersQuery.error.traceId}
          onRetry={() => ordersQuery.refetch()}
        />
      ) : (
        <DataTable<SalesOrder & Record<string, unknown>>
          ariaLabel="Sales orders list"
          data={rows}
          columns={ORDER_COLUMNS}
          csvFilename="sales-orders.csv"
          onRowClick={(row) => navigate(`/sales/orders/${row.id}`)}
          emptyTitle="No sales orders found"
          emptyDescription="Create a sales order to reserve stock against a customer account."
          emptyAction={
            canCreate ? (
              <Button
                variant="primary"
                icon={<ShoppingCart className="h-4 w-4" aria-hidden="true" />}
                onClick={openModal}
              >
                New sales order
              </Button>
            ) : undefined
          }
        />
      )}

      <ModalDialog
        open={modalOpen}
        onOpenChange={setModalOpen}
        title="New Sales Order"
        description="Atomically creates and reserves stock using server-enforced idempotency."
      >
        <form
          onSubmit={handleSubmit((vals) => {
            setFormError(null);
            createMutation.mutate(vals);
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

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field
              id="so-customer"
              label="Customer"
              required
              error={errors.customer_id?.message}
            >
              <SelectInput id="so-customer" {...register("customer_id")}>
                <option value="">Select customer...</option>
                {(customersQuery.data?.results ?? []).map((cust) => (
                  <option key={cust.id} value={cust.id}>
                    {cust.code} — {cust.name}
                  </option>
                ))}
              </SelectInput>
            </Field>

            <Field
              id="so-warehouse"
              label="Warehouse"
              required
              error={errors.warehouse_id?.message}
            >
              <SelectInput id="so-warehouse" {...register("warehouse_id")}>
                <option value="">Select warehouse...</option>
                {(warehousesQuery.data?.results ?? []).map((wh) => (
                  <option key={wh.id} value={wh.id}>
                    {wh.code} — {wh.name}
                  </option>
                ))}
              </SelectInput>
            </Field>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-ink-secondary">
                Order Lines
              </span>
              <Button
                variant="ghost"
                size="sm"
                icon={<Plus className="h-3.5 w-3.5" aria-hidden="true" />}
                onClick={() => append({ product_id: "", quantity: "1" })}
              >
                Add line
              </Button>
            </div>
            {fields.map((field, index) => (
              <div
                key={field.id}
                className="grid grid-cols-1 gap-3 rounded-control border border-border bg-canvas p-3 sm:grid-cols-[1fr_120px_auto]"
              >
                <Field
                  id={`so-line-prod-${index}`}
                  label="Product"
                  required
                  error={errors.lines?.[index]?.product_id?.message}
                >
                  <SelectInput
                    id={`so-line-prod-${index}`}
                    {...register(`lines.${index}.product_id`)}
                  >
                    <option value="">Select product...</option>
                    {(productsQuery.data?.results ?? []).map((prod) => (
                      <option key={prod.id} value={prod.id}>
                        {prod.sku} — {prod.name} ({formatMoney(prod.unit_price, prod.currency)})
                      </option>
                    ))}
                  </SelectInput>
                </Field>

                <Field
                  id={`so-line-qty-${index}`}
                  label="Qty"
                  required
                  error={errors.lines?.[index]?.quantity?.message}
                >
                  <TextInput
                    id={`so-line-qty-${index}`}
                    type="number"
                    min="0.01"
                    step="0.01"
                    {...register(`lines.${index}.quantity`)}
                  />
                </Field>

                <div className="flex items-end">
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={fields.length <= 1}
                    aria-label="Remove order line"
                    onClick={() => remove(index)}
                  >
                    <Trash2 className="h-4 w-4 text-danger-text" aria-hidden="true" />
                  </Button>
                </div>
              </div>
            ))}
          </div>

          <Field id="so-notes" label="Notes" error={errors.notes?.message}>
            <TextInput
              id="so-notes"
              placeholder="Delivery instructions or reference"
              {...register("notes")}
            />
          </Field>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={createMutation.isPending}>
              Create & reserve order
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
