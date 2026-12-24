import { useEffect, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Banknote, Ban, FileText, Plus } from "lucide-react";
import { useForm } from "react-hook-form";
import { useSearchParams } from "react-router-dom";
import { z } from "zod";
import { ApiError, apiRequest } from "../api/client";
import type {
  CustomerPayment,
  EntityTimelineResponse,
  Invoice,
  Paginated,
  SalesOrder,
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

const INVOICE_SEVERITY: Record<string, BadgeSeverity> = {
  issued: "info",
  partially_paid: "warning",
  paid: "success",
  void: "danger",
};

const createInvoiceSchema = z.object({
  sales_order_id: z.string().min(1, "Select a dispatched sales order."),
  due_date: z.string().optional(),
  notes: z.string().max(500).optional(),
});
type CreateInvoiceForm = z.infer<typeof createInvoiceSchema>;

const paymentSchema = z.object({
  amount: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) > 0, "Amount must be > 0."),
  reference: z.string().max(120).optional(),
  notes: z.string().max(300).optional(),
});
type PaymentForm = z.infer<typeof paymentSchema>;

const INVOICE_COLUMNS: ColumnDef<Invoice & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "invoice_number",
    header: "Invoice #",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">
        {row.original.invoice_number}
      </span>
    ),
  },
  {
    accessorKey: "sales_order_number",
    header: "Sales Order",
    cell: ({ row }) => <span className="font-mono text-xs">{row.original.sales_order_number}</span>,
  },
  { accessorKey: "customer_name", header: "Customer" },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        label={row.original.status.replace("_", " ")}
        severity={INVOICE_SEVERITY[row.original.status] ?? "neutral"}
      />
    ),
  },
  {
    accessorKey: "total_amount",
    header: "Total",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums">
        {formatMoney(row.original.total_amount, row.original.currency)}
      </span>
    ),
  },
  {
    accessorKey: "balance_due",
    header: "Balance Due",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono font-semibold tabular-nums">
        {formatMoney(row.original.balance_due, row.original.currency)}
      </span>
    ),
  },
];

export default function InvoicesPage() {
  const { user } = useAuth();
  const { pushToast, confirmAction } = useFeedback();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const [search, setSearch] = useState("");
  const [selectedInvoice, setSelectedInvoice] = useState<Invoice | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [invKey, setInvKey] = useState(() => crypto.randomUUID());
  const [payKey, setPayKey] = useState(() => crypto.randomUUID());
  const [modalError, setModalError] = useState<ApiError | null>(null);

  const canWriteFinance = user ? ["finance", "manager", "admin"].includes(user.role) : false;

  const createForm = useForm<CreateInvoiceForm>({
    resolver: zodResolver(createInvoiceSchema),
    defaultValues: { sales_order_id: "", due_date: "", notes: "" },
  });

  const payForm = useForm<PaymentForm>({
    resolver: zodResolver(paymentSchema),
    defaultValues: { amount: "", reference: "", notes: "" },
  });

  useEffect(() => {
    const soParam = searchParams.get("sales_order_id");
    if (soParam && canWriteFinance) {
      createForm.setValue("sales_order_id", soParam);
      setCreateOpen(true);
      setSearchParams({});
    }
  }, [canWriteFinance, createForm, searchParams, setSearchParams]);

  const invoicesQuery = useQuery({
    queryKey: ["finance", "invoices", search],
    queryFn: () => {
      const qs = new URLSearchParams({ page_size: "50" });
      if (search.trim()) qs.set("search", search.trim());
      return apiRequest<Paginated<Invoice>>(`/api/v1/finance/invoices/?${qs.toString()}`);
    },
  });

  const dispatchedOrdersQuery = useQuery({
    queryKey: ["sales", "orders", "dispatched"],
    queryFn: () =>
      apiRequest<Paginated<SalesOrder>>("/api/v1/sales/orders/?status=dispatched&page_size=50"),
    enabled: createOpen,
  });

  const paymentsQuery = useQuery({
    queryKey: ["finance", "payments", selectedInvoice?.id],
    queryFn: () =>
      apiRequest<Paginated<CustomerPayment>>(
        `/api/v1/finance/payments/?invoice_id=${selectedInvoice!.id}`
      ),
    enabled: Boolean(selectedInvoice),
  });

  const timelineQuery = useQuery({
    queryKey: ["audit", "timeline", "finance.Invoice", selectedInvoice?.id],
    queryFn: () =>
      apiRequest<EntityTimelineResponse>(
        `/api/v1/audit/entity-timeline/?target_type=finance.Invoice&target_id=${selectedInvoice!.id}`
      ),
    enabled: Boolean(selectedInvoice),
  });

  const invalidateFinance = () => {
    queryClient.invalidateQueries({ queryKey: ["finance"] });
    queryClient.invalidateQueries({ queryKey: ["sales"] });
    queryClient.invalidateQueries({ queryKey: ["reporting", "dashboard"] });
    queryClient.invalidateQueries({ queryKey: ["audit"] });
  };

  const createMutation = useMutation({
    mutationFn: (vals: CreateInvoiceForm) =>
      apiRequest<Invoice>("/api/v1/finance/invoices/", {
        method: "POST",
        headers: { "Idempotency-Key": invKey },
        body: {
          sales_order_id: vals.sales_order_id,
          ...(vals.due_date ? { due_date: vals.due_date } : {}),
          notes: vals.notes ?? "",
        },
      }),
    onSuccess: (created) => {
      invalidateFinance();
      setSelectedInvoice(created);
      setInvKey(crypto.randomUUID());
      setCreateOpen(false);
      setModalError(null);
      createForm.reset();
      pushToast({
        tone: "success",
        title: "Invoice posted to GL",
        detail: `${created.invoice_number} (${formatMoney(created.total_amount, created.currency)})`,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) setModalError(err);
    },
  });

  const paymentMutation = useMutation({
    mutationFn: (vals: PaymentForm) =>
      apiRequest<CustomerPayment>("/api/v1/finance/payments/", {
        method: "POST",
        headers: { "Idempotency-Key": payKey },
        body: {
          invoice_id: selectedInvoice!.id,
          amount: vals.amount,
          reference: vals.reference ?? "",
          notes: vals.notes ?? "",
        },
      }),
    onSuccess: (pmt) => {
      invalidateFinance();
      setPayKey(crypto.randomUUID());
      setPaymentOpen(false);
      setModalError(null);
      payForm.reset();
      pushToast({
        tone: "success",
        title: "Payment recorded",
        detail: `${pmt.payment_number} (${formatMoney(pmt.amount, pmt.currency)})`,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) setModalError(err);
    },
  });

  const voidMutation = useMutation({
    mutationFn: (inv: Invoice) =>
      apiRequest<Invoice>(`/api/v1/finance/invoices/${inv.id}/void/`, {
        method: "POST",
        body: { reason: "Voided via finance portal" },
      }),
    onSuccess: (voided) => {
      invalidateFinance();
      setSelectedInvoice(voided);
      pushToast({
        tone: "success",
        title: "Invoice voided",
        detail: `Reversing journal entry posted for ${voided.invoice_number}.`,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const rows = (invoicesQuery.data?.results ?? []) as (Invoice & Record<string, unknown>)[];
  const activeInvoice = selectedInvoice
    ? rows.find((r) => r.id === selectedInvoice.id) ?? selectedInvoice
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Invoices & Payments"
        subtitle="Customer billing, accounts receivable ledger, payments, and reversing void entries"
        actions={
          canWriteFinance ? (
            <Button
              variant="primary"
              icon={<Plus className="h-4 w-4" aria-hidden="true" />}
              onClick={() => {
                setModalError(null);
                setInvKey(crypto.randomUUID());
                setCreateOpen(true);
              }}
            >
              Create invoice
            </Button>
          ) : undefined
        }
      />

      <Panel>
        <Field id="inv-search" label="Filter invoices">
          <TextInput
            id="inv-search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search invoice #, SO #, or customer name..."
          />
        </Field>
      </Panel>

      {invoicesQuery.isLoading ? (
        <TableSkeleton rows={5} cols={6} />
      ) : invoicesQuery.error instanceof ApiError ? (
        <TraceErrorBanner
          code={invoicesQuery.error.code}
          message={invoicesQuery.error.message}
          traceId={invoicesQuery.error.traceId}
          onRetry={() => invoicesQuery.refetch()}
        />
      ) : (
        <DataTable<Invoice & Record<string, unknown>>
          ariaLabel="Customer invoices"
          data={rows}
          columns={INVOICE_COLUMNS}
          csvFilename="invoices.csv"
          onRowClick={(row) => {
            setSelectedInvoice(row);
            payForm.setValue("amount", row.balance_due);
          }}
          emptyTitle="No invoices posted yet"
          emptyDescription="Generate an invoice after dispatching a customer sales order."
          emptyAction={
            canWriteFinance ? (
              <Button
                variant="primary"
                icon={<FileText className="h-4 w-4" aria-hidden="true" />}
                onClick={() => setCreateOpen(true)}
              >
                Create invoice
              </Button>
            ) : undefined
          }
        />
      )}

      {activeInvoice && (
        <Panel
          title={`${activeInvoice.invoice_number} — ${activeInvoice.customer_name}`}
          actions={
            canWriteFinance ? (
              <div className="flex flex-wrap gap-2">
                {Number(activeInvoice.balance_due) > 0 && activeInvoice.status !== "void" && (
                  <Button
                    variant="primary"
                    size="sm"
                    icon={<Banknote className="h-4 w-4" aria-hidden="true" />}
                    onClick={() => {
                      setModalError(null);
                      setPayKey(crypto.randomUUID());
                      payForm.setValue("amount", activeInvoice.balance_due);
                      setPaymentOpen(true);
                    }}
                  >
                    Record payment
                  </Button>
                )}
                {Number(activeInvoice.amount_paid) === 0 && activeInvoice.status !== "void" && (
                  <Button
                    variant="danger"
                    size="sm"
                    icon={<Ban className="h-4 w-4" aria-hidden="true" />}
                    loading={voidMutation.isPending}
                    onClick={() =>
                      confirmAction({
                        title: `Void ${activeInvoice.invoice_number}?`,
                        description:
                          "Posts an immutable reversing journal entry (DR Revenue/Tax, CR Accounts Receivable).",
                        confirmLabel: "Void & reverse",
                        destructive: true,
                        onConfirm: async () => {
                          await voidMutation.mutateAsync(activeInvoice);
                        },
                      })
                    }
                  >
                    Void invoice
                  </Button>
                )}
              </div>
            ) : undefined
          }
        >
          <div className="space-y-5">
            <dl className="m-0 grid grid-cols-2 gap-4 sm:grid-cols-4">
              <div>
                <dt className="text-xs text-ink-secondary">Issue / Due Date</dt>
                <dd className="m-0 mt-1 text-sm text-ink">
                  {activeInvoice.issue_date} / {activeInvoice.due_date}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-ink-secondary">Total</dt>
                <dd className="m-0 mt-1 font-mono text-sm font-semibold tabular-nums text-ink">
                  {formatMoney(activeInvoice.total_amount, activeInvoice.currency)}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-ink-secondary">Paid</dt>
                <dd className="m-0 mt-1 font-mono text-sm tabular-nums text-success-text">
                  {formatMoney(activeInvoice.amount_paid, activeInvoice.currency)}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-ink-secondary">Balance Due</dt>
                <dd className="m-0 mt-1 font-mono text-base font-semibold tabular-nums text-ink">
                  {formatMoney(activeInvoice.balance_due, activeInvoice.currency)}
                </dd>
              </div>
            </dl>

            <div className="overflow-x-auto rounded-control border border-border">
              <table className="w-full border-collapse text-sm">
                <thead className="bg-surface-subtle text-xs text-ink-secondary">
                  <tr>
                    <th className="px-3 py-2 text-start">SKU</th>
                    <th className="px-3 py-2 text-start">Item</th>
                    <th className="px-3 py-2 text-end">Qty</th>
                    <th className="px-3 py-2 text-end">Unit Price</th>
                    <th className="px-3 py-2 text-end">Line Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {activeInvoice.lines.map((ln) => (
                    <tr key={ln.id}>
                      <td className="px-3 py-2 font-mono text-xs">{ln.product_sku}</td>
                      <td className="px-3 py-2">{ln.product_name}</td>
                      <td className="px-3 py-2 text-end font-mono tabular-nums">
                        {formatQuantity(ln.quantity)}
                      </td>
                      <td className="px-3 py-2 text-end font-mono tabular-nums">
                        {formatMoney(ln.unit_price_snapshot, ln.currency)}
                      </td>
                      <td className="px-3 py-2 text-end font-mono font-semibold tabular-nums">
                        {formatMoney(ln.line_total, ln.currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {(paymentsQuery.data?.results.length ?? 0) > 0 && (
              <div className="space-y-2">
                <h3 className="m-0 text-xs font-semibold uppercase tracking-wider text-ink-secondary">
                  Posted Customer Payments
                </h3>
                <ul className="m-0 list-none space-y-1.5 p-0">
                  {paymentsQuery.data!.results.map((pmt) => (
                    <li
                      key={pmt.id}
                      className="flex items-center justify-between rounded-control border border-border bg-canvas px-3 py-2 text-sm"
                    >
                      <span>
                        <span className="font-mono font-medium">{pmt.payment_number}</span>{" "}
                        <span className="text-ink-secondary">({pmt.payment_date})</span>
                      </span>
                      <span className="font-mono font-semibold tabular-nums text-success-text">
                        {formatMoney(pmt.amount, pmt.currency)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <AuditTimeline entries={timelineQuery.data?.results ?? []} />
          </div>
        </Panel>
      )}

      <ModalDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="Create Customer Invoice"
        description="Generates an invoice and posts DR Accounts Receivable / CR Revenue to GL."
      >
        <form
          onSubmit={createForm.handleSubmit((vals) =>
            confirmAction({
              title: "Post sales invoice to General Ledger?",
              description:
                "Creates an immutable financial invoice and posts balanced AR/Revenue entries.",
              confirmLabel: "Create & post invoice",
              onConfirm: async () => {
                await createMutation.mutateAsync(vals);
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
            id="inv-so"
            label="Dispatched sales order"
            required
            error={createForm.formState.errors.sales_order_id?.message}
          >
            <SelectInput id="inv-so" {...createForm.register("sales_order_id")}>
              <option value="">Select dispatched order...</option>
              {(dispatchedOrdersQuery.data?.results ?? []).map((so) => (
                <option key={so.id} value={so.id}>
                  {so.order_number} — {so.customer_name} ({formatMoney(so.total_amount, so.currency)})
                </option>
              ))}
            </SelectInput>
          </Field>
          <Field id="inv-due" label="Due date (optional)" error={createForm.formState.errors.due_date?.message}>
            <TextInput id="inv-due" type="date" {...createForm.register("due_date")} />
          </Field>
          <Field id="inv-notes" label="Notes" error={createForm.formState.errors.notes?.message}>
            <TextInput id="inv-notes" placeholder="Net 30 terms" {...createForm.register("notes")} />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={createMutation.isPending}>
              Review & post invoice
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={paymentOpen}
        onOpenChange={setPaymentOpen}
        title="Record Customer Payment"
        description="Posts DR Cash / CR Accounts Receivable and reduces open invoice balance."
      >
        <form
          onSubmit={payForm.handleSubmit((vals) =>
            confirmAction({
              title: `Post payment of ${formatMoney(vals.amount)}?`,
              description: `Applies payment to ${activeInvoice?.invoice_number} and credits Accounts Receivable.`,
              confirmLabel: "Post payment",
              onConfirm: async () => {
                await paymentMutation.mutateAsync(vals);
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
            id="pay-amt"
            label="Payment amount"
            required
            error={payForm.formState.errors.amount?.message}
          >
            <TextInput
              id="pay-amt"
              type="number"
              step="0.01"
              min="0.01"
              {...payForm.register("amount")}
            />
          </Field>
          <Field
            id="pay-ref"
            label="Bank / Wire Reference"
            error={payForm.formState.errors.reference?.message}
          >
            <TextInput id="pay-ref" placeholder="WIRE-2026-0091" {...payForm.register("reference")} />
          </Field>
          <Field id="pay-notes" label="Notes" error={payForm.formState.errors.notes?.message}>
            <TextInput id="pay-notes" placeholder="Full settlement" {...payForm.register("notes")} />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setPaymentOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={paymentMutation.isPending}>
              Review & post payment
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
