import type { Meta, StoryObj } from "@storybook/react";
import type { ColumnDef } from "@tanstack/react-table";
import { DataTable } from "./DataTable";
import { PipelineBarChart } from "./PipelineBarChart";
import { StatusBadge } from "./StatusBadge";
import { ValuationBarChart } from "./ValuationBarChart";

const meta: Meta = {
  title: "Design System/Charts & Data Grid",
  tags: ["autodocs"],
};

export default meta;

interface AttentionRow extends Record<string, unknown> {
  reference: string;
  party: string;
  issue: string;
  severity: "warning" | "danger" | "info";
  amount: string;
}

const COLUMNS: ColumnDef<AttentionRow, unknown>[] = [
  {
    accessorKey: "reference",
    header: "Reference",
    cell: ({ row }) => (
      <span className="font-mono text-[13px] font-medium text-ink">
        {row.original.reference}
      </span>
    ),
  },
  {
    accessorKey: "party",
    header: "Item / Customer",
  },
  {
    accessorKey: "issue",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge label={row.original.issue} severity={row.original.severity} />
    ),
  },
  {
    accessorKey: "amount",
    header: "Impact",
    meta: { align: "right" },
    cell: ({ row }) => (
      <span className="font-mono tabular-nums text-ink">{row.original.amount}</span>
    ),
  },
];

const SAMPLE_ROWS: AttentionRow[] = [
  {
    reference: "OAK-PLANK-8FT",
    party: "TimberCraft Supplies",
    issue: "Shortage",
    severity: "danger",
    amount: "40 units",
  },
  {
    reference: "PR-2026-0005",
    party: "Nordic Living Retailers",
    issue: "Awaiting approval",
    severity: "warning",
    amount: "$4,200.00",
  },
  {
    reference: "SO-2026-0008",
    party: "Hearth & Hall Furniture",
    issue: "In production",
    severity: "info",
    amount: "$6,840.00",
  },
];

export const PipelineChart: StoryObj = {
  render: () => (
    <div className="max-w-xl">
      <PipelineBarChart
        title="Order-to-cash pipeline"
        stages={[
          { key: "reserved", label: "Reserved", count: 8 },
          { key: "in_production", label: "In production", count: 5 },
          { key: "dispatched", label: "Dispatched", count: 11 },
          { key: "invoiced", label: "Invoiced", count: 9 },
        ]}
      />
    </div>
  ),
};

export const ValuationChart: StoryObj = {
  render: () => (
    <div className="max-w-xl">
      <ValuationBarChart
        title="Inventory valuation by category"
        data={[
          { product_type: "raw_material", label: "Raw Materials", total_value: 28450 },
          { product_type: "finished_good", label: "Finished Goods", total_value: 19620 },
          { product_type: "subassembly", label: "Subassemblies", total_value: 6200 },
        ]}
      />
    </div>
  ),
};

export const AttentionGrid: StoryObj = {
  render: () => (
    <DataTable
      ariaLabel="Needs attention items"
      data={SAMPLE_ROWS}
      columns={COLUMNS}
      csvFilename="attention.csv"
    />
  ),
};
