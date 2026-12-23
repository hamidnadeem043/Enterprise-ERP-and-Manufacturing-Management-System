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
        <div key={idx} className="rounded-panel border border-border bg-surface p-4 space-y-2">
          <SkeletonBlock className="h-4 w-28" />
          <SkeletonBlock className="h-7 w-20" />
          <SkeletonBlock className="h-3.5 w-36" />
        </div>
      ))}
    </div>
  );
}

export function TableSkeleton({ rows = 5, cols = 4 }: { rows?: number; cols?: number }) {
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
      <div className="divide-y divide-border p-4 space-y-3">
        {Array.from({ length: rows }).map((_, r) => (
          <div key={r} className="grid gap-4 pt-2" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
            {Array.from({ length: cols }).map((__, c) => (
              <SkeletonBlock key={c} className="h-4 w-full" />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
