import { useState } from "react";
import * as Tabs from "@radix-ui/react-tabs";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { ApiError, apiRequest } from "../api/client";
import type { Account, Paginated } from "../api/types";
import { DataTable } from "../components/ui/DataTable";
import { Field, PageHeader, Panel, SelectInput } from "../components/ui/FormControls";
import { KpiCard } from "../components/ui/KpiCard";
import { KpiRowSkeleton, TableSkeleton } from "../components/ui/Skeleton";
import { StatusBadge } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";
import { formatMoney, formatQuantity } from "../lib/format";

interface TrialBalanceRow extends Record<string, unknown> {
  account_id: string;
  code: string;
  name: string;
  account_type: string;
  normal_balance: string;
  total_debit: string;
  total_credit: string;
  net_balance: string;
}

interface TrialBalanceReport {
  accounts: TrialBalanceRow[];
  grand_total_debit: string;
  grand_total_credit: string;
  is_balanced: boolean;
}

interface LedgerMovement extends Record<string, unknown> {
  entry_id: string;
  entry_number: string;
  entry_date: string;
  description: string;
  debit: string;
  credit: string;
  running_balance: string;
}

interface AccountLedgerReport {
  account_code: string;
  account_name: string;
  normal_balance: string;
  closing_balance: string;
  movements: LedgerMovement[];
}

interface ArAgingInvoiceRow extends Record<string, unknown> {
  invoice_id: string;
  invoice_number: string;
  customer_name: string;
  due_date: string;
  balance_due: string;
  days_past_due: number;
  bucket: string;
}

interface ArAgingReport {
  as_of_date: string;
  total_ar: string;
  buckets: {
    current: string;
    days_1_30: string;
    days_31_60: string;
    days_61_90: string;
    days_over_90: string;
  };
  invoices: ArAgingInvoiceRow[];
}

interface InvValuationItem extends Record<string, unknown> {
  sku: string;
  product_name: string;
  warehouse_code: string;
  quantity_on_hand: string;
  average_unit_cost: string;
  inventory_value: string;
}

interface InvValuationReport {
  items: InvValuationItem[];
  subledger_total_value: string;
  gl_raw_inventory_balance: string;
  gl_finished_goods_inventory_balance: string;
  gl_total_inventory_balance: string;
  variance: string;
  is_reconciled: boolean;
}

const TB_COLUMNS: ColumnDef<TrialBalanceRow, unknown>[] = [
  { accessorKey: "code", header: "Code", cell: ({ row }) => <span className="font-mono text-xs">{row.original.code}</span> },
  { accessorKey: "name", header: "Account" },
  { accessorKey: "total_debit", header: "Debit", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono tabular-nums">{formatMoney(row.original.total_debit)}</span> },
  { accessorKey: "total_credit", header: "Credit", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono tabular-nums">{formatMoney(row.original.total_credit)}</span> },
  { accessorKey: "net_balance", header: "Net Balance", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono font-semibold tabular-nums">{formatMoney(row.original.net_balance)}</span> },
];

const LEDGER_COLUMNS: ColumnDef<LedgerMovement, unknown>[] = [
  { accessorKey: "entry_date", header: "Date" },
  { accessorKey: "entry_number", header: "Journal #", cell: ({ row }) => <span className="font-mono text-xs">{row.original.entry_number}</span> },
  { accessorKey: "description", header: "Description" },
  { accessorKey: "debit", header: "Debit", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono tabular-nums">{formatMoney(row.original.debit)}</span> },
  { accessorKey: "credit", header: "Credit", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono tabular-nums">{formatMoney(row.original.credit)}</span> },
  { accessorKey: "running_balance", header: "Balance", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono font-semibold tabular-nums">{formatMoney(row.original.running_balance)}</span> },
];

const AR_COLUMNS: ColumnDef<ArAgingInvoiceRow, unknown>[] = [
  { accessorKey: "invoice_number", header: "Invoice #", cell: ({ row }) => <span className="font-mono text-xs">{row.original.invoice_number}</span> },
  { accessorKey: "customer_name", header: "Customer" },
  { accessorKey: "due_date", header: "Due Date" },
  { accessorKey: "days_past_due", header: "Days Past Due", meta: { align: "right" } },
  { accessorKey: "balance_due", header: "Balance Due", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono font-semibold tabular-nums">{formatMoney(row.original.balance_due)}</span> },
];

const VAL_COLUMNS: ColumnDef<InvValuationItem, unknown>[] = [
  { accessorKey: "sku", header: "SKU", cell: ({ row }) => <span className="font-mono text-xs">{row.original.sku}</span> },
  { accessorKey: "product_name", header: "Product" },
  { accessorKey: "warehouse_code", header: "Warehouse" },
  { accessorKey: "quantity_on_hand", header: "On Hand", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono tabular-nums">{formatQuantity(row.original.quantity_on_hand)}</span> },
  { accessorKey: "average_unit_cost", header: "Avg Cost", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono tabular-nums">{formatMoney(row.original.average_unit_cost)}</span> },
  { accessorKey: "inventory_value", header: "Value", meta: { align: "right" }, cell: ({ row }) => <span className="font-mono font-semibold tabular-nums">{formatMoney(row.original.inventory_value)}</span> },
];

export default function FinanceReportsPage() {
  const [accountCode, setAccountCode] = useState("1100");

  const tbQuery = useQuery({
    queryKey: ["finance", "reports", "trial-balance"],
    queryFn: () => apiRequest<TrialBalanceReport>("/api/v1/finance/reports/trial-balance/"),
  });

  const accountsQuery = useQuery({
    queryKey: ["finance", "accounts"],
    queryFn: () => apiRequest<Paginated<Account>>("/api/v1/finance/accounts/?page_size=100"),
  });

  const ledgerQuery = useQuery({
    queryKey: ["finance", "reports", "account-ledger", accountCode],
    queryFn: () =>
      apiRequest<AccountLedgerReport>(
        `/api/v1/finance/reports/account-ledger/?account_code=${encodeURIComponent(accountCode)}`
      ),
    enabled: Boolean(accountCode),
  });

  const arQuery = useQuery({
    queryKey: ["finance", "reports", "ar-aging"],
    queryFn: () => apiRequest<ArAgingReport>("/api/v1/finance/reports/ar-aging/"),
  });

  const valQuery = useQuery({
    queryKey: ["finance", "reports", "inventory-valuation"],
    queryFn: () =>
      apiRequest<InvValuationReport>("/api/v1/finance/reports/inventory-valuation/"),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Financial Reports"
        subtitle="Trial Balance, Account Ledger, Accounts Receivable Aging, and GL Inventory Reconciliation"
      />

      <Tabs.Root defaultValue="trial-balance" className="space-y-4">
        <Tabs.List className="flex flex-wrap gap-2 border-b border-border pb-2" aria-label="Finance reports">
          <Tabs.Trigger
            value="trial-balance"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Trial Balance
          </Tabs.Trigger>
          <Tabs.Trigger
            value="account-ledger"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Account Ledger
          </Tabs.Trigger>
          <Tabs.Trigger
            value="ar-aging"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            AR Aging
          </Tabs.Trigger>
          <Tabs.Trigger
            value="inv-valuation"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Inventory Tie-Out
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="trial-balance" className="space-y-4">
          {tbQuery.isLoading ? (
            <TableSkeleton rows={6} cols={5} />
          ) : tbQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={tbQuery.error.code}
              message={tbQuery.error.message}
              traceId={tbQuery.error.traceId}
              onRetry={() => tbQuery.refetch()}
            />
          ) : tbQuery.data ? (
            <>
              <Panel
                title="Trial Balance Tie-Out"
                actions={
                  <StatusBadge
                    label={tbQuery.data.is_balanced ? "Balanced" : "Out of balance"}
                    severity={tbQuery.data.is_balanced ? "success" : "danger"}
                  />
                }
              >
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <KpiCard
                    label="Grand Total Debits"
                    value={formatMoney(tbQuery.data.grand_total_debit)}
                    subtitle="Posted entries only"
                  />
                  <KpiCard
                    label="Grand Total Credits"
                    value={formatMoney(tbQuery.data.grand_total_credit)}
                    subtitle="Enforced equal at PostgreSQL commit"
                  />
                </div>
              </Panel>
              <DataTable<TrialBalanceRow>
                ariaLabel="Trial balance report"
                data={tbQuery.data.accounts}
                columns={TB_COLUMNS}
                csvFilename="trial-balance.csv"
              />
            </>
          ) : null}
        </Tabs.Content>

        <Tabs.Content value="account-ledger" className="space-y-4">
          <Panel>
            <div className="max-w-md">
              <Field id="ledger-acct" label="Select GL Account">
                <SelectInput
                  id="ledger-acct"
                  value={accountCode}
                  onChange={(e) => setAccountCode(e.target.value)}
                >
                  {(accountsQuery.data?.results ?? []).map((a) => (
                    <option key={a.id} value={a.code}>
                      {a.code} — {a.name}
                    </option>
                  ))}
                </SelectInput>
              </Field>
            </div>
          </Panel>
          {ledgerQuery.isLoading ? (
            <TableSkeleton rows={5} cols={6} />
          ) : ledgerQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={ledgerQuery.error.code}
              message={ledgerQuery.error.message}
              traceId={ledgerQuery.error.traceId}
              onRetry={() => ledgerQuery.refetch()}
            />
          ) : ledgerQuery.data ? (
            <DataTable<LedgerMovement>
              ariaLabel="Account ledger movements"
              data={ledgerQuery.data.movements}
              columns={LEDGER_COLUMNS}
              csvFilename={`ledger-${accountCode}.csv`}
              emptyTitle="No posted activity on this account"
              emptyDescription="Transactions posted to this GL account appear chronologically here."
            />
          ) : null}
        </Tabs.Content>

        <Tabs.Content value="ar-aging" className="space-y-4">
          {arQuery.isLoading ? (
            <KpiRowSkeleton count={4} />
          ) : arQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={arQuery.error.code}
              message={arQuery.error.message}
              traceId={arQuery.error.traceId}
              onRetry={() => arQuery.refetch()}
            />
          ) : arQuery.data ? (
            <>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <KpiCard label="Total AR" value={formatMoney(arQuery.data.total_ar)} subtitle={`As of ${arQuery.data.as_of_date}`} tone="brand" />
                <KpiCard label="Current" value={formatMoney(arQuery.data.buckets.current)} subtitle="Not yet past due" />
                <KpiCard label="1–30 Days Past Due" value={formatMoney(arQuery.data.buckets.days_1_30)} subtitle="Early follow-up" />
                <KpiCard label="Over 30 Days" value={formatMoney(Number(arQuery.data.buckets.days_31_60) + Number(arQuery.data.buckets.days_61_90) + Number(arQuery.data.buckets.days_over_90))} subtitle="Requires collections action" tone={Number(arQuery.data.buckets.days_31_60) > 0 ? "warning" : "default"} />
              </div>
              <DataTable<ArAgingInvoiceRow>
                ariaLabel="AR aging invoices"
                data={arQuery.data.invoices}
                columns={AR_COLUMNS}
                csvFilename="ar-aging.csv"
                emptyTitle="Zero open receivables"
                emptyDescription="All issued customer invoices have been paid in full."
              />
            </>
          ) : null}
        </Tabs.Content>

        <Tabs.Content value="inv-valuation" className="space-y-4">
          {valQuery.isLoading ? (
            <KpiRowSkeleton count={3} />
          ) : valQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={valQuery.error.code}
              message={valQuery.error.message}
              traceId={valQuery.error.traceId}
              onRetry={() => valQuery.refetch()}
            />
          ) : valQuery.data ? (
            <>
              <Panel
                title="Inventory Sub-Ledger vs General Ledger Tie-Out"
                actions={
                  <StatusBadge
                    label={valQuery.data.is_reconciled ? "Reconciled to the cent" : "Variance detected"}
                    severity={valQuery.data.is_reconciled ? "success" : "danger"}
                  />
                }
              >
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                  <KpiCard label="Stock Sub-Ledger" value={formatMoney(valQuery.data.subledger_total_value)} subtitle="Sum of moving-average balances" />
                  <KpiCard label="GL Inventory Total" value={formatMoney(valQuery.data.gl_total_inventory_balance)} subtitle="Raw + Finished Goods GL accounts" />
                  <KpiCard label="Tie-Out Variance" value={formatMoney(valQuery.data.variance)} subtitle="Must equal $0.00" />
                </div>
              </Panel>
              <DataTable<InvValuationItem>
                ariaLabel="Inventory valuation report"
                data={valQuery.data.items}
                columns={VAL_COLUMNS}
                csvFilename="inventory-valuation.csv"
              />
            </>
          ) : null}
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}
