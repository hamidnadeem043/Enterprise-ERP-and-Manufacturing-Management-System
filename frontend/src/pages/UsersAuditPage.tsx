import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { LockOpen, ShieldCheck, UserX } from "lucide-react";
import { ApiError, apiRequest } from "../api/client";
import type { AuditLog, Paginated, UserPublic } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Button } from "../components/ui/Button";
import { DataTable } from "../components/ui/DataTable";
import { useFeedback } from "../components/ui/FeedbackContext";
import { PageHeader } from "../components/ui/FormControls";
import { TableSkeleton } from "../components/ui/Skeleton";
import { StatusBadge } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";
import { formatDateTime } from "../lib/format";

const AUDIT_COLUMNS: ColumnDef<AuditLog & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "created_at",
    header: "Timestamp",
    cell: ({ row }) => (
      <span className="text-xs text-ink-secondary">{formatDateTime(row.original.created_at)}</span>
    ),
  },
  {
    accessorKey: "action",
    header: "Action",
    cell: ({ row }) => <span className="font-mono text-xs font-medium">{row.original.action}</span>,
  },
  { accessorKey: "actor_username", header: "Actor" },
  { accessorKey: "actor_role", header: "Role" },
  {
    accessorKey: "trace_id",
    header: "Trace ID",
    cell: ({ row }) => (
      <span className="font-mono text-xs text-ink-secondary">{row.original.trace_id}</span>
    ),
  },
];

export default function UsersAuditPage() {
  const { user } = useAuth();
  const { pushToast, confirmAction } = useFeedback();
  const queryClient = useQueryClient();

  const isAdmin = user?.role === "admin";

  const usersQuery = useQuery({
    queryKey: ["accounts", "users"],
    queryFn: () => apiRequest<Paginated<UserPublic>>("/api/v1/accounts/users/?page_size=50"),
  });

  const auditQuery = useQuery({
    queryKey: ["audit", "logs"],
    queryFn: () => apiRequest<Paginated<AuditLog>>("/api/v1/audit/logs/?page_size=50"),
  });

  const unlockMutation = useMutation({
    mutationFn: (userId: string) =>
      apiRequest<UserPublic>(`/api/v1/accounts/users/${userId}/unlock/`, { method: "POST", body: {} }),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["accounts", "users"] });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
      pushToast({ tone: "success", title: "Account unlocked", detail: updated.username });
    },
    onError: (err) => {
      if (err instanceof ApiError) pushToast({ tone: "error", title: err.message, detail: err.traceId });
    },
  });

  const deactivateMutation = useMutation({
    mutationFn: (target: UserPublic) =>
      apiRequest<UserPublic>(`/api/v1/accounts/users/${target.id}/`, {
        method: "PATCH",
        body: { is_active: false },
      }),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["accounts", "users"] });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
      pushToast({
        tone: "success",
        title: "User deactivated",
        detail: `${updated.username} disabled without deleting audit history.`,
      });
    },
    onError: (err) => {
      if (err instanceof ApiError) pushToast({ tone: "error", title: err.message, detail: err.traceId });
    },
  });

  const userColumns: ColumnDef<UserPublic & Record<string, unknown>, unknown>[] = [
    {
      accessorKey: "username",
      header: "Username",
      cell: ({ row }) => <span className="font-mono text-xs font-semibold">{row.original.username}</span>,
    },
    { accessorKey: "full_name", header: "Full Name" },
    {
      accessorKey: "role",
      header: "Role",
      cell: ({ row }) => <StatusBadge label={row.original.role} severity="info" />,
    },
    {
      accessorKey: "is_active",
      header: "Status",
      cell: ({ row }) => (
        <StatusBadge
          label={
            row.original.is_locked
              ? "Locked"
              : row.original.is_active
                ? "Active"
                : "Deactivated"
          }
          severity={
            row.original.is_locked
              ? "danger"
              : row.original.is_active
                ? "success"
                : "neutral"
          }
        />
      ),
    },
    {
      id: "actions",
      header: "Actions",
      cell: ({ row }) => {
        if (!isAdmin || row.original.id === user?.id) {
          return <span className="text-xs text-ink-secondary">—</span>;
        }
        return (
          <div className="flex gap-2">
            {row.original.is_locked && (
              <Button
                variant="secondary"
                size="sm"
                icon={<LockOpen className="h-3.5 w-3.5" aria-hidden="true" />}
                onClick={() => unlockMutation.mutate(row.original.id)}
              >
                Unlock
              </Button>
            )}
            {row.original.is_active && (
              <Button
                variant="danger"
                size="sm"
                icon={<UserX className="h-3.5 w-3.5" aria-hidden="true" />}
                onClick={() =>
                  confirmAction({
                    title: `Deactivate ${row.original.username}?`,
                    description:
                      "Revokes access cleanly while keeping immutable audit trail entries intact.",
                    confirmLabel: "Deactivate user",
                    destructive: true,
                    onConfirm: async () => {
                      await deactivateMutation.mutateAsync(row.original);
                    },
                  })
                }
              >
                Deactivate
              </Button>
            )}
          </div>
        );
      },
    },
  ];

  const userRows = (usersQuery.data?.results ?? []) as (UserPublic & Record<string, unknown>)[];
  const auditRows = (auditQuery.data?.results ?? []) as (AuditLog & Record<string, unknown>)[];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Users & Security Audit Log"
        subtitle="Role assignments, lockout unlock controls, and immutable security audit stream"
      />

      <Tabs.Root defaultValue="users" className="space-y-4">
        <Tabs.List className="flex gap-2 border-b border-border pb-2" aria-label="Admin sections">
          <Tabs.Trigger
            value="users"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Users ({userRows.length})
          </Tabs.Trigger>
          <Tabs.Trigger
            value="audit"
            className="rounded-control px-3 py-1.5 text-sm font-medium text-ink-secondary data-[state=active]:bg-primary-tint data-[state=active]:text-primary-text"
          >
            Audit Log ({auditRows.length})
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="users">
          {usersQuery.isLoading ? (
            <TableSkeleton rows={5} cols={5} />
          ) : usersQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={usersQuery.error.code}
              message={usersQuery.error.message}
              traceId={usersQuery.error.traceId}
              onRetry={() => usersQuery.refetch()}
            />
          ) : (
            <DataTable<UserPublic & Record<string, unknown>>
              ariaLabel="Users directory"
              data={userRows}
              columns={userColumns}
              csvFilename="users.csv"
              emptyTitle="No users listed"
              emptyDescription="Use manage.py seed_dev_users or create_initial_admin to provision accounts."
              emptyAction={
                <span className="inline-flex items-center gap-1.5 text-xs text-ink-secondary">
                  <ShieldCheck className="h-4 w-4" aria-hidden="true" /> RBAC enforced
                </span>
              }
            />
          )}
        </Tabs.Content>

        <Tabs.Content value="audit">
          {auditQuery.isLoading ? (
            <TableSkeleton rows={6} cols={5} />
          ) : auditQuery.error instanceof ApiError ? (
            <TraceErrorBanner
              code={auditQuery.error.code}
              message={auditQuery.error.message}
              traceId={auditQuery.error.traceId}
              onRetry={() => auditQuery.refetch()}
            />
          ) : (
            <DataTable<AuditLog & Record<string, unknown>>
              ariaLabel="Security audit log"
              data={auditRows}
              columns={AUDIT_COLUMNS}
              csvFilename="audit-log.csv"
            />
          )}
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}
