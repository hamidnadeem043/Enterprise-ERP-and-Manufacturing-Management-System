import type { Meta, StoryObj } from "@storybook/react";
import { Plus, RotateCcw } from "lucide-react";
import { Button } from "./Button";
import { EmptyState } from "./EmptyState";
import { KpiCard } from "./KpiCard";
import { KpiRowSkeleton, TableSkeleton } from "./Skeleton";
import { StatusBadge } from "./StatusBadge";
import { TraceErrorBanner } from "./TraceErrorBanner";

const meta: Meta = {
  title: "Design System/Primitives",
  tags: ["autodocs"],
};

export default meta;

export const Buttons: StoryObj = {
  render: () => (
    <div className="flex flex-wrap items-center gap-3">
      <Button variant="primary" icon={<Plus className="h-4 w-4" />}>
        New sales order
      </Button>
      <Button variant="secondary">Export CSV</Button>
      <Button variant="ghost" icon={<RotateCcw className="h-4 w-4" />}>
        Reset filters
      </Button>
      <Button variant="danger">Cancel order</Button>
      <Button variant="primary" loading>
        Saving order
      </Button>
    </div>
  ),
};

export const StatusBadges: StoryObj = {
  render: () => (
    <div className="flex flex-wrap items-center gap-2">
      <StatusBadge label="Reserved" severity="info" />
      <StatusBadge label="Dispatched" severity="success" />
      <StatusBadge label="Awaiting approval" severity="warning" />
      <StatusBadge label="Shortage" severity="danger" />
      <StatusBadge label="Draft" severity="neutral" />
    </div>
  ),
};

export const KpiCards: StoryObj = {
  render: () => (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <KpiCard
        label="Open sales orders"
        value={14}
        subtitle="4 awaiting dispatch"
        tone="default"
      />
      <KpiCard
        label="Below reorder level"
        value={3}
        subtitle="OAK-PLANK-8FT short by 40 units"
        tone="warning"
      />
      <KpiCard
        label="Pending approvals"
        value={5}
        subtitle="3 requisitions awaiting review"
        tone="brand"
      />
      <KpiCard
        label="Receivables"
        value="$18,450.00"
        subtitle="Across 6 posted invoices"
        tone="default"
      />
    </div>
  ),
};

export const ErrorAndEmptyStates: StoryObj = {
  render: () => (
    <div className="space-y-4">
      <TraceErrorBanner
        code="insufficient_stock"
        message="Unable to reserve OAK-PLANK-8FT: only 12 units available."
        traceId="trc-8f3c21a094d1"
        onRetry={() => {}}
      />
      <EmptyState
        title="No sales orders yet"
        description="Create the first sales order for Nordic Living Retailers to begin fulfillment."
        action={<Button variant="primary">Create sales order</Button>}
      />
    </div>
  ),
};

export const Skeletons: StoryObj = {
  render: () => (
    <div className="space-y-4">
      <KpiRowSkeleton count={4} />
      <TableSkeleton rows={3} cols={4} />
    </div>
  ),
};
