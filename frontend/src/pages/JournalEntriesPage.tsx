import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { BookOpen, CheckCircle2, Lock, Plus, RotateCcw, Send, Unlock } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, apiRequest } from "../api/client";
import type {
  Account,
  AccountingPeriod,
  EntityTimelineResponse,
  JournalEntry,
  Paginated,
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
import { formatMoney } from "../lib/format";

const JOURNAL_SEVERITY: Record<string, BadgeSeverity> = {
  draft: "neutral",
  submitted: "warning",
  posted: "success",
};

const manualJournalSchema = z.object({
  entry_date: z.string().optional(),
  description: z.string().trim().min(3, "Description is required.").max(300),
  debit_account_id: z.string().min(1, "Select debit account."),
  credit_account_id: z.string().min(1, "Select credit account."),
  amount: z
    .string()
    .trim()
    .refine((v) => !Number.isNaN(Number(v)) && Number(v) > 0, "Amount must be > 0."),
});
type ManualJournalForm = z.infer<typeof manualJournalSchema>;

const JOURNAL_COLUMNS: ColumnDef<JournalEntry & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "entry_number",
    header: "Journal #",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-semibold text-ink">{row.original.entry_number}</span>
    ),
  },
  { accessorKey: "entry_date", header: "Date" },
  { accessorKey: "description", header: "Description" },
  { accessorKey: "source_type", header: "Source" },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        label={row.original.status}
        severity={JOURNAL_SEVERITY[row.original.status] ?? "neutral"}
      />
    ),
  },
];

const ACCOUNT_COLUMNS: ColumnDef<Account & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "code",
    header: "Code",
    cell: ({ row }) => <span className="font-mono text-xs font-semibold">{row.original.code}</span>,
  },
  { accessorKey: "name", header: "Account Name" },
  { accessorKey: "account_type", header: "Type" },
  { accessorKey: "normal_balance", header: "Normal Side" },
];

export default function JournalEntriesPage() {
  const { user } = useAuth();
  const { pushToast, confirmAction } = useFeedback();
  const queryClient = useQueryClient();

  const [selectedJournal, setSelectedJournal] = useState<JournalEntry | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [modalError, setModalError] = useState<ApiError | null>(null);

  const canWriteJournal = user ? ["finance", "manager", "admin"].includes(user.role) : false;
  const canPostOrPeriod = user ? ["finance", "manager", "admin"].includes(user.role) : false;

  const journalsQuery = useQuery({
    queryKey: ["finance", "journals"],
    queryFn: () =>
      apiRequest<Paginated<JournalEntry>>("/api/v1/finance/journal-entries/?page_size=50"),
  });

  const accountsQuery = useQuery({
    queryKey: ["finance", "accounts"],
    queryFn: () => apiRequest<Paginated<Account>>("/api/v1/finance/accounts/?page_size=100"),
  });

  const periodsQuery = useQuery({
    queryKey: ["finance", "periods"],
    queryFn: () =>
      apiRequest<Paginated<AccountingPeriod>>("/api/v1/finance/periods/?page_size=50"),
  });

  const timelineQuery = useQuery({
    queryKey: ["audit", "timeline", "finance.JournalEntry", selectedJournal?.id],
    queryFn: () =>
      apiRequest<EntityTimelineResponse>(
        `/api/v1/audit/entity-timeline/?target_type=finance.JournalEntry&target_id=${selectedJournal!.id}`
      ),
    enabled: Boolean(selectedJournal),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["finance"] });
    queryClient.invalidateQueries({ queryKey: ["audit"] });
    queryClient.invalidateQueries({ queryKey: ["reporting", "dashboard"] });
  };

  const form = useForm<ManualJournalForm>({
    resolver: zodResolver(manualJournalSchema),
    defaultValues: {
      entry_date: "",
      description: "",
      debit_account_id: "",
      credit_account_id: "",
      amount: "100.00",
    },
  });

  const createMutation = useMutation({
    mutationFn: (vals: ManualJournalForm) =>
      apiRequest<JournalEntry>("/api/v1/finance/journal-entries/", {
        method: "POST",
        body: {
          ...(vals.entry_date ? { entry_date: vals.entry_date } : {}),
          description: vals.description,
          lines: [
            {
              account_id: vals.debit_account_id,
              debit: vals.amount,
              credit: "0.00",
              description: vals.description,
            },
            {
              account_id: vals.credit_account_id,
              debit: "0.00",
              credit: vals.amount,
              description: vals.description,
            },
          ],
        },
      }),
    onSuccess: (created) => {
      invalidateAll();
      setSelectedJournal(created);
      setCreateOpen(false);
      setModalError(null);
      form.reset();
      pushToast({ tone: "success", title: "Draft manual journal created", detail: created.entry_number });
    },
    onError: (err) => {
      if (err instanceof ApiError) setModalError(err);
    },
  });

  const journalActionMutation = useMutation({
    mutationFn: ({
      entryId,
      action,
      body = {},
    }: {
      entryId: string;
      action: "submit" | "post" | "reverse";
      body?: unknown;
    }) =>
      apiRequest<JournalEntry>(`/api/v1/finance/journal-entries/${entryId}/${action}/`, {
        method: "POST",
        body,
      }),
    onSuccess: (updated, vars) => {
      invalidateAll();
      setSelectedJournal(updated);
      pushToast({
        tone: "success",
        title: `Journal entry ${vars.action} succeeded`,
        detail: updated.entry_number,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const periodMutation = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "close" | "reopen" }) =>
      apiRequest<AccountingPeriod>(`/api/v1/finance/periods/${id}/${action}/`, {
        method: "POST",
        body: {},
      }),
    onSuccess: (p, vars) => {
      invalidateAll();
      pushToast({
        tone: "success",
        title: `Accounting period ${vars.action}d`,
        detail: p.name,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({ tone: "error", title: err.message, detail: err.traceId });
      }
    },
  });

  const journalRows = (journalsQuery.data?.results ?? []) as (JournalEntry &
    Record<string, unknown>)[];
  const accountRows = (accountsQuery.data?.results ?? []) as (Account & Record<string, unknown>)[];
  const activeEntry = selectedJournal
    ? journalRows.find((j) => j.id === selectedJournal.id) ?? selectedJournal
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="General Ledger & Journals"
        subtitle="Immutable double-entry journal ledger, Chart of Accounts, and period controls"
        actions={
          canWriteJournal ? (
            <Button
              variant="primary"
              icon={<Plus className="h-4 w-4" aria-hidden="true" />}
              onClick={() => {
                setModalError(null);
                setCreateOpen(true);
              }}
            >
              New manual journal
            </Button>
          ) : undefined
        }
      />

      <Tabs.Root defaultValue="journals" className="space-y-4">
        <Tabs.List className="flex gap-2 border-b border-border pb-2" aria-label="Ledger tabs">
          <Tabs.Trigger
            value="journals"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Journal Entries ({journalRows.length})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="periods"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Accounting Periods ({periodsQuery.data?.results.length ?? 0})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="coa"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Chart of Accounts ({accountRows.length})
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="journals" className="space-y-6">
          {journalsQuery.isLoading ? (
            <TableSkeleton rows={5} cols={5} />
          ) : journalsQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={journalsQuery.error.code}
              message={journalsQuery.error.message}
              traceId={journalsQuery.error.traceId}
              onRetry={() => journalsQuery.refetch()}
            />
          ) : (
            <DataTable<JournalEntry & Record<string, unknown>>
              ariaLabel="Journal entries"
              data={journalRows}
              columns={JOURNAL_COLUMNS}
              csvFilename="journal-entries.csv"
              onRowClick={setSelectedJournal}
              emptyTitle="No journal entries yet"
              emptyDescription="Automatic postings from receipts, production, dispatch, and invoices appear here."
              emptyAction={
                canWriteJournal ? (
                  <Button
                    variant="primary"
                    icon={<BookOpen className="h-4 w-4" aria-hidden="true" />}
                    onClick={() => setCreateOpen(true)}
                  >
                    Create manual journal
                  </Button>
                ) : undefined
              }
            />
          )}

          {activeEntry && (
            <Panel
              title={`${activeEntry.entry_number} — ${activeEntry.description}`}
              actions={
                canWriteJournal ? (
                  <div className="flex flex-wrap items-center gap-2">
                    {activeEntry.status === "draft" && (
                      <Button
                        variant="primary"
                        size="sm"
                        icon={<Send className="h-4 w-4" aria-hidden="true" />}
                        loading={journalActionMutation.isPending}
                        onClick={() =>
                          journalActionMutation.mutate({ entryId: activeEntry.id, action: "submit" })
                        }
                      >
                        Submit for posting
                      </Button>
                    )}
                    {activeEntry.status === "submitted" &&
                      canPostOrPeriod &&
                      user?.id !== activeEntry.created_by && (
                        <Button
                          variant="primary"
                          size="sm"
                          icon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                          onClick={() =>
                            confirmAction({
                              title: `Post ${activeEntry.entry_number} to General Ledger?`,
                              description: "Posted entries become permanently immutable.",
                              confirmLabel: "Post journal",
                              onConfirm: async () => {
                                await journalActionMutation.mutateAsync({
                                  entryId: activeEntry.id,
                                  action: "post",
                                });
                              },
                            })
                          }
                        >
                          Post entry
                        </Button>
                      )}
                    {activeEntry.status === "submitted" && user?.id === activeEntry.created_by && (
                      <StatusBadge
                        label="Separation of duties: creator cannot post"
                        severity="warning"
                      />
                    )}
                    {activeEntry.status === "posted" && !activeEntry.reversed_entry && (
                      <Button
                        variant="danger"
                        size="sm"
                        icon={<RotateCcw className="h-4 w-4" aria-hidden="true" />}
                        onClick={() =>
                          confirmAction({
                            title: `Reverse ${activeEntry.entry_number}?`,
                            description: "Creates an equal-and-opposite reversing journal entry.",
                            confirmLabel: "Create reversal",
                            destructive: true,
                            onConfirm: async () => {
                              await journalActionMutation.mutateAsync({
                                entryId: activeEntry.id,
                                action: "reverse",
                                body: { reason: "Reversal requested via GL view" },
                              });
                            },
                          })
                        }
                      >
                        Reverse entry
                      </Button>
                    )}
                  </div>
                ) : undefined
              }
            >
              <div className="space-y-4">
                <div className="overflow-x-auto rounded-control border border-border">
                  <table className="w-full border-collapse text-sm">
                    <thead className="bg-surface-subtle text-xs text-ink-secondary">
                      <tr>
                        <th className="px-3 py-2 text-start">Code</th>
                        <th className="px-3 py-2 text-start">Account</th>
                        <th className="px-3 py-2 text-end">Debit</th>
                        <th className="px-3 py-2 text-end">Credit</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {activeEntry.lines.map((ln) => (
                        <tr key={ln.id}>
                          <td className="px-3 py-2 font-mono text-xs">{ln.account_code}</td>
                          <td className="px-3 py-2">{ln.account_name}</td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatMoney(ln.debit, activeEntry.currency)}
                          </td>
                          <td className="px-3 py-2 text-end font-mono tabular-nums">
                            {formatMoney(ln.credit, activeEntry.currency)}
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

        <Tabs.Content value="periods">
          <Panel title="Fiscal Accounting Periods">
            <div className="space-y-2">
              {(periodsQuery.data?.results ?? []).map((period) => (
                <div
                  key={period.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-canvas px-4 py-3"
                >
                  <div>
                    <p className="m-0 text-sm font-semibold text-ink">{period.name}</p>
                    <p className="m-0 text-xs text-ink-secondary">
                      {period.start_date} to {period.end_date}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <StatusBadge
                      label={period.status}
                      severity={period.status === "open" ? "success" : "danger"}
                    />
                    {canPostOrPeriod &&
                      (period.status === "open" ? (
                        <Button
                          variant="danger"
                          size="sm"
                          icon={<Lock className="h-3.5 w-3.5" aria-hidden="true" />}
                          onClick={() =>
                            confirmAction({
                              title: `Close accounting period ${period.name}?`,
                              description: "Blocks any new journal postings inside this date range.",
                              confirmLabel: "Close period",
                              destructive: true,
                              onConfirm: async () => {
                                await periodMutation.mutateAsync({ id: period.id, action: "close" });
                              },
                            })
                          }
                        >
                          Close period
                        </Button>
                      ) : (
                        <Button
                          variant="secondary"
                          size="sm"
                          icon={<Unlock className="h-3.5 w-3.5" aria-hidden="true" />}
                          onClick={() =>
                            confirmAction({
                              title: `Reopen accounting period ${period.name}?`,
                              description: "Allows journal postings in this period again (audited).",
                              confirmLabel: "Reopen period",
                              onConfirm: async () => {
                                await periodMutation.mutateAsync({ id: period.id, action: "reopen" });
                              },
                            })
                          }
                        >
                          Reopen period
                        </Button>
                      ))}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </Tabs.Content>

        <Tabs.Content value="coa">
          <DataTable<Account & Record<string, unknown>>
            ariaLabel="Chart of Accounts"
            data={accountRows}
            columns={ACCOUNT_COLUMNS}
            csvFilename="chart-of-accounts.csv"
          />
        </Tabs.Content>
      </Tabs.Root>

      <ModalDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        title="New Balanced Manual Journal"
        description="Total debits must equal total credits; another finance user or manager must post it."
      >
        <form
          onSubmit={form.handleSubmit((vals) => {
            setModalError(null);
            createMutation.mutate(vals);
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
          <Field id="je-date" label="Entry date (optional)" error={form.formState.errors.entry_date?.message}>
            <TextInput id="je-date" type="date" {...form.register("entry_date")} />
          </Field>
          <Field
            id="je-desc"
            label="Description"
            required
            error={form.formState.errors.description?.message}
          >
            <TextInput
              id="je-desc"
              placeholder="Monthly utility accrual"
              {...form.register("description")}
            />
          </Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field
              id="je-dr"
              label="Debit account"
              required
              error={form.formState.errors.debit_account_id?.message}
            >
              <SelectInput id="je-dr" {...form.register("debit_account_id")}>
                <option value="">Select account...</option>
                {accountRows.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.code} — {a.name}
                  </option>
                ))}
              </SelectInput>
            </Field>
            <Field
              id="je-cr"
              label="Credit account"
              required
              error={form.formState.errors.credit_account_id?.message}
            >
              <SelectInput id="je-cr" {...form.register("credit_account_id")}>
                <option value="">Select account...</option>
                {accountRows.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.code} — {a.name}
                  </option>
                ))}
              </SelectInput>
            </Field>
          </div>
          <Field id="je-amt" label="Balanced amount" required error={form.formState.errors.amount?.message}>
            <TextInput id="je-amt" type="number" step="0.01" min="0.01" {...form.register("amount")} />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={createMutation.isPending}>
              Create draft journal
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
