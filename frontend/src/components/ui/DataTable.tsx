import { useState, type ReactNode } from "react";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, Columns3, Download } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "../../lib/format";
import { Button } from "./Button";
import { EmptyState } from "./EmptyState";
import { TableSkeleton } from "./Skeleton";

export interface DataTableProps<TData> {
  data: TData[];
  columns: ColumnDef<TData, unknown>[];
  loading?: boolean;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyAction?: ReactNode;
  csvFilename?: string;
  pagination?: {
    page: number;
    pageSize: number;
    totalCount: number;
    onPageChange: (nextPage: number) => void;
  };
  toolbarSlot?: ReactNode;
  onRowClick?: (row: TData) => void;
  enableColumnToggle?: boolean;
  enableCsvExport?: boolean;
  ariaLabel?: string;
}

function escapeCsvCell(value: unknown): string {
  const str = value === null || value === undefined ? "" : String(value);
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function DataTable<TData extends Record<string, unknown>>({
  data,
  columns,
  loading = false,
  emptyTitle = "No records found",
  emptyDescription = "No entries match your current view.",
  emptyAction,
  csvFilename,
  pagination,
  toolbarSlot,
  onRowClick,
  enableColumnToggle = true,
  enableCsvExport = true,
  ariaLabel = "Data table",
}: DataTableProps<TData>) {
  const { t } = useTranslation();
  const [sorting, setSorting] = useState<SortingState>([]);
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({});

  const table = useReactTable({
    data,
    columns,
    state: { sorting, columnVisibility },
    onSortingChange: setSorting,
    onColumnVisibilityChange: setColumnVisibility,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  const handleExportCsv = () => {
    const visibleCols = table.getVisibleLeafColumns();
    const header = visibleCols
      .map((c) => escapeCsvCell(typeof c.columnDef.header === "string" ? c.columnDef.header : c.id))
      .join(",");
    const rows = table.getRowModel().rows.map((row) =>
      visibleCols
        .map((c) => escapeCsvCell(row.getValue(c.id)))
        .join(",")
    );
    const blob = new Blob([[header, ...rows].join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = csvFilename ?? "export.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return <TableSkeleton rows={5} cols={Math.max(3, columns.length)} />;
  }

  return (
    <div className="rounded-panel border border-border bg-surface">
      {(toolbarSlot || enableColumnToggle || (enableCsvExport && csvFilename)) && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">{toolbarSlot}</div>
          <div className="flex items-center gap-2">
            {enableColumnToggle && (
              <DropdownMenu.Root>
                <DropdownMenu.Trigger asChild>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={<Columns3 className="h-3.5 w-3.5" aria-hidden="true" />}
                  >
                    {t("common.columns")}
                  </Button>
                </DropdownMenu.Trigger>
                <DropdownMenu.Portal>
                  <DropdownMenu.Content
                    align="end"
                    className="z-50 min-w-[180px] rounded-panel border border-border bg-surface p-2 shadow-overlay"
                  >
                    {table
                      .getAllLeafColumns()
                      .filter((col) => col.getCanHide())
                      .map((col) => (
                        <DropdownMenu.CheckboxItem
                          key={col.id}
                          checked={col.getIsVisible()}
                          onCheckedChange={(val) => col.toggleVisibility(Boolean(val))}
                          className="flex cursor-pointer items-center gap-2 rounded-control px-2 py-1.5 text-[13px] text-ink outline-none hover:bg-surface-subtle"
                        >
                          <input
                            type="checkbox"
                            readOnly
                            checked={col.getIsVisible()}
                            className="h-3.5 w-3.5 accent-primary"
                          />
                          <span>
                            {typeof col.columnDef.header === "string"
                              ? col.columnDef.header
                              : col.id}
                          </span>
                        </DropdownMenu.CheckboxItem>
                      ))}
                  </DropdownMenu.Content>
                </DropdownMenu.Portal>
              </DropdownMenu.Root>
            )}
            {enableCsvExport && csvFilename && data.length > 0 && (
              <Button
                variant="secondary"
                size="sm"
                icon={<Download className="h-3.5 w-3.5" aria-hidden="true" />}
                onClick={handleExportCsv}
              >
                {t("common.exportCsv")}
              </Button>
            )}
          </div>
        </div>
      )}

      {data.length === 0 ? (
        <div className="p-4">
          <EmptyState
            title={emptyTitle}
            description={emptyDescription}
            action={emptyAction}
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-start text-[13px]" aria-label={ariaLabel}>
            <thead className="sticky top-0 z-10 border-b border-border bg-surface-subtle">
              {table.getHeaderGroups().map((headerGroup) => (
                <tr key={headerGroup.id}>
                  {headerGroup.headers.map((header) => {
                    const meta = header.column.columnDef.meta as { align?: "right" } | undefined;
                    const canSort = header.column.getCanSort();
                    const sorted = header.column.getIsSorted();
                    return (
                      <th
                        key={header.id}
                        scope="col"
                        className={cn(
                          "px-4 py-2.5 font-medium text-ink-secondary whitespace-nowrap",
                          meta?.align === "right" ? "text-end" : "text-start"
                        )}
                      >
                        {header.isPlaceholder ? null : canSort ? (
                          <button
                            type="button"
                            onClick={header.column.getToggleSortingHandler()}
                            className="inline-flex items-center gap-1 text-inherit hover:text-ink cursor-pointer"
                          >
                            <span>
                              {flexRender(
                                header.column.columnDef.header,
                                header.getContext()
                              )}
                            </span>
                            {sorted === "asc" ? (
                              <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                            ) : sorted === "desc" ? (
                              <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                            ) : (
                              <ArrowUpDown className="h-3.5 w-3.5 opacity-50" aria-hidden="true" />
                            )}
                          </button>
                        ) : (
                          flexRender(header.column.columnDef.header, header.getContext())
                        )}
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
            <tbody className="divide-y divide-border">
              {table.getRowModel().rows.map((row) => (
                <tr
                  key={row.id}
                  onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                  className={cn(
                    "transition-colors duration-150",
                    onRowClick && "cursor-pointer hover:bg-surface-subtle"
                  )}
                >
                  {row.getVisibleCells().map((cell) => {
                    const meta = cell.column.columnDef.meta as { align?: "right" } | undefined;
                    return (
                      <td
                        key={cell.id}
                        className={cn(
                          "px-4 py-2.5 text-ink align-middle",
                          meta?.align === "right" && "text-end tabular-nums"
                        )}
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {pagination && pagination.totalCount > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5 text-[12px] text-ink-secondary">
          <span className="tabular-nums">
            Page {pagination.page} of{" "}
            {Math.max(1, Math.ceil(pagination.totalCount / pagination.pageSize))} (
            {pagination.totalCount} total)
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={pagination.page <= 1}
              onClick={() => pagination.onPageChange(pagination.page - 1)}
            >
              {t("common.previous")}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={pagination.page * pagination.pageSize >= pagination.totalCount}
              onClick={() => pagination.onPageChange(pagination.page + 1)}
            >
              {t("common.next")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
