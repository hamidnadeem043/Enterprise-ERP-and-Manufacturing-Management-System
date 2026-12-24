import { cn } from "../../lib/format";

export function SkeletonBlock({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("animate-pulse rounded-control bg-surface-subtle", className)}
    />
  );
}

export function KpiRowSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div
      role="status"
      className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
      aria-busy="true"
      aria-label="Loading summary metrics"
    >
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="space-y-2 rounded-panel border border-border bg-surface p-4">
          <SkeletonBlock className="h-4 w-28" />
          <SkeletonBlock className="h-7 w-20" />
          <SkeletonBlock className="h-3.5 w-36" />
        </div>
      ))}
    </div>
  );
}

const GRID_COL_CLASSES: Record<number, string> = {
  2: "grid-cols-2",
  3: "grid-cols-3",
  4: "grid-cols-4",
  5: "grid-cols-5",
  6: "grid-cols-6",
};

export function TableSkeleton({ rows = 5, cols = 4 }: { rows?: number; cols?: number }) {
  const colClass = GRID_COL_CLASSES[cols] ?? "grid-cols-4";
  return (
    <div
      role="status"
      className="overflow-hidden rounded-panel border border-border bg-surface"
      aria-busy="true"
      aria-label="Loading table data"
    >
      <div className="border-b border-border bg-surface-subtle px-4 py-3">
        <SkeletonBlock className="h-4 w-48" />
      </div>
      <div className="space-y-3 divide-y divide-border p-4">
        {Array.from({ length: rows }).map((_, r) => (
          <div key={r} className={cn("grid gap-4 pt-2", colClass)}>
            {Array.from({ length: cols }).map((__, c) => (
              <SkeletonBlock key={c} className="h-4 w-full" />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
