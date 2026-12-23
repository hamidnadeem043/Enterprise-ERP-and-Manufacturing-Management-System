import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react";
import { AuditTimeline } from "./AuditTimeline";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";
import { OrderLifecycleStepper } from "./OrderLifecycleStepper";
import { ToastRegion } from "./ToastRegion";

const meta: Meta = {
  title: "Design System/Domain & Overlays",
  tags: ["autodocs"],
};

export default meta;

export const OrderStepper: StoryObj = {
  render: () => (
    <OrderLifecycleStepper
      stages={[
        {
          key: "reserved",
          label: "Reserved",
          state: "completed",
          reference: "SO-2026-0008",
          timestamp: "2026-12-22T10:15:00Z",
        },
        {
          key: "procurement",
          label: "Procurement",
          state: "completed",
          reference: "PO-2026-0004",
          timestamp: "2026-12-22T11:30:00Z",
        },
        {
          key: "production",
          label: "Production",
          state: "current",
          reference: "WO-2026-0011",
          timestamp: null,
        },
        {
          key: "dispatched",
          label: "Dispatched",
          state: "pending",
          reference: null,
          timestamp: null,
        },
        {
          key: "invoiced",
          label: "Invoiced",
          state: "pending",
          reference: null,
          timestamp: null,
        },
      ]}
    />
  ),
};

export const Timeline: StoryObj = {
  render: () => (
    <AuditTimeline
      entries={[
        {
          id: "11111111-1111-1111-1111-111111111111",
          actor_username: "manager1",
          actor_role: "manager",
          action: "procurement.requisition.approved",
          before_values: { status: "submitted" },
          after_values: { status: "approved", notes: "Approved for oak replenishment" },
          trace_id: "trc-19ab40c",
          created_at: "2026-12-22T10:45:00Z",
        },
        {
          id: "22222222-2222-2222-2222-222222222222",
          actor_username: "sales1",
          actor_role: "sales",
          action: "sales.order.reserved",
          before_values: {},
          after_values: { order_number: "SO-2026-0008", status: "reserved" },
          trace_id: "trc-08ff22b",
          created_at: "2026-12-22T09:12:00Z",
        },
      ]}
    />
  ),
};

export const ConfirmModalAndToasts: StoryObj = {
  render: () => {
    const Demo = () => {
      const [open, setOpen] = useState(false);
      return (
        <div className="space-y-4">
          <Button variant="danger" onClick={() => setOpen(true)}>
            Void posted invoice
          </Button>
          <ConfirmDialog
            open={open}
            onOpenChange={setOpen}
            title="Void invoice INV-2026-0003?"
            description="This creates a permanent reversing journal entry and reopens receivables for SO-2026-0008."
            confirmLabel="Post reversal"
            destructive
            onConfirm={() => setOpen(false)}
          />
          <ToastRegion
            toasts={[
              {
                id: "t1",
                tone: "success",
                title: "Purchase order issued",
                detail: "PO-2026-0004 sent to TimberCraft Supplies.",
              },
            ]}
            onDismiss={() => {}}
          />
        </div>
      );
    };
    return <Demo />;
  },
};
