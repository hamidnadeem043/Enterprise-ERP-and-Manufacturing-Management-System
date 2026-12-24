import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus, Users } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ApiError, apiRequest } from "../api/client";
import type { Customer, Paginated } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Button } from "../components/ui/Button";
import { DataTable } from "../components/ui/DataTable";
import { useFeedback } from "../components/ui/FeedbackContext";
import { Field, ModalDialog, PageHeader, TextInput } from "../components/ui/FormControls";
import { TableSkeleton } from "../components/ui/Skeleton";
import { StatusBadge } from "../components/ui/StatusBadge";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";

const customerSchema = z.object({
  code: z.string().trim().min(2, "Customer code is required.").max(32),
  name: z.string().trim().min(2, "Customer name is required.").max(150),
  email: z.string().trim().email("Enter a valid email.").optional().or(z.literal("")),
  phone: z.string().trim().max(32).optional(),
  billing_address: z.string().trim().max(500).optional(),
});

type CustomerFormValues = z.infer<typeof customerSchema>;

const CUSTOMER_COLUMNS: ColumnDef<Customer & Record<string, unknown>, unknown>[] = [
  {
    accessorKey: "code",
    header: "Code",
    cell: ({ row }) => (
      <span className="font-mono text-xs font-medium text-ink">{row.original.code}</span>
    ),
  },
  { accessorKey: "name", header: "Customer Name" },
  { accessorKey: "email", header: "Email" },
  { accessorKey: "phone", header: "Phone" },
  {
    accessorKey: "is_active",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        label={row.original.is_active ? "Active" : "Inactive"}
        severity={row.original.is_active ? "success" : "neutral"}
      />
    ),
  },
];

export default function CustomersPage() {
  const { user } = useAuth();
  const { pushToast } = useFeedback();
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);

  const canCreate = user ? ["sales", "manager", "admin"].includes(user.role) : false;

  const customersQuery = useQuery({
    queryKey: ["sales", "customers"],
    queryFn: () => apiRequest<Paginated<Customer>>("/api/v1/sales/customers/?page_size=50"),
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CustomerFormValues>({
    resolver: zodResolver(customerSchema),
    defaultValues: { code: "", name: "", email: "", phone: "", billing_address: "" },
  });

  const createMutation = useMutation({
    mutationFn: (values: CustomerFormValues) =>
      apiRequest<Customer>("/api/v1/sales/customers/", {
        method: "POST",
        body: {
          code: values.code.toUpperCase(),
          name: values.name,
          email: values.email || "",
          phone: values.phone || "",
          billing_address: values.billing_address || "",
        },
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["sales", "customers"] });
      pushToast({
        tone: "success",
        title: "Customer created",
        detail: `${created.code} — ${created.name}`,
      });
      reset();
      setModalOpen(false);
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        pushToast({
          tone: "error",
          title: err.message,
          detail: err.traceId ? `Trace ID: ${err.traceId}` : err.code,
        });
      }
    },
  });

  const rows = (customersQuery.data?.results ?? []) as (Customer & Record<string, unknown>)[];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Customers"
        subtitle="B2B retail and commercial accounts within your company scope"
        actions={
          canCreate ? (
            <Button
              variant="primary"
              icon={<Plus className="h-4 w-4" aria-hidden="true" />}
              onClick={() => setModalOpen(true)}
            >
              New customer
            </Button>
          ) : undefined
        }
      />

      {customersQuery.isLoading ? (
        <TableSkeleton rows={5} cols={5} />
      ) : customersQuery.error instanceof ApiError ? (
        <TraceErrorBanner
          code={customersQuery.error.code}
          message={customersQuery.error.message}
          traceId={customersQuery.error.traceId}
          onRetry={() => customersQuery.refetch()}
        />
      ) : (
        <DataTable<Customer & Record<string, unknown>>
          ariaLabel="Customers list"
          data={rows}
          columns={CUSTOMER_COLUMNS}
          csvFilename="customers.csv"
          emptyTitle="No customers recorded"
          emptyDescription="Add a customer account before creating sales orders."
          emptyAction={
            canCreate ? (
              <Button
                variant="primary"
                icon={<Users className="h-4 w-4" aria-hidden="true" />}
                onClick={() => setModalOpen(true)}
              >
                Create customer
              </Button>
            ) : undefined
          }
        />
      )}

      <ModalDialog
        open={modalOpen}
        onOpenChange={setModalOpen}
        title="New Customer"
        description="Creates an active customer record for sales orders and invoicing."
      >
        <form
          onSubmit={handleSubmit((vals) => createMutation.mutate(vals))}
          className="space-y-4"
          noValidate
        >
          <Field id="cust-code" label="Customer code" required error={errors.code?.message}>
            <TextInput id="cust-code" placeholder="e.g. CUST-NORDIC" {...register("code")} />
          </Field>
          <Field id="cust-name" label="Customer name" required error={errors.name?.message}>
            <TextInput
              id="cust-name"
              placeholder="e.g. Nordic Living Retailers"
              {...register("name")}
            />
          </Field>
          <Field id="cust-email" label="Billing email" error={errors.email?.message}>
            <TextInput
              id="cust-email"
              type="email"
              placeholder="orders@nordicliving.example"
              {...register("email")}
            />
          </Field>
          <Field id="cust-phone" label="Phone" error={errors.phone?.message}>
            <TextInput id="cust-phone" placeholder="+1-555-0142" {...register("phone")} />
          </Field>
          <Field
            id="cust-address"
            label="Billing address"
            error={errors.billing_address?.message}
          >
            <TextInput
              id="cust-address"
              placeholder="210 Harbor Way, Portland"
              {...register("billing_address")}
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={createMutation.isPending}>
              Create customer
            </Button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
