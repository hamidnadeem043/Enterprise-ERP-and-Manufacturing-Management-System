import { cn } from "../../lib/format";

export interface PipelineStageDatum {
  key: "reserved" | "in_production" | "dispatched" | "invoiced";
  label: string;
  count: number;
}

export interface PipelineBarChartProps {
  title: string;
  stages: PipelineStageDatum[];
}

export function PipelineBarChart({ title, stages }: PipelineBarChartProps) {
  const maxVal = Math.max(1, ...stages.map((s) => s.count));

  return (
    <section
      className="rounded-panel border border-border bg-surface p-4"
      aria-label={title}
    >
      <h2 className="mt-0 mb-4 text-[15px] font-semibold text-ink">{title}</h2>
      <div className="space-y-3.5">
        {stages.map((stage) => {
          const pct = stage.count === 0 ? 0 : Math.max(4, Math.round((stage.count / maxVal) * 100));
          const isInvoiced = stage.key === "invoiced";

          return (
            <div key={stage.key} className="grid grid-cols-[112px_1fr_36px] items-center gap-3">
              <span className="text-[13px] text-ink-secondary">{stage.label}</span>
              <div
                className={cn(
                  "h-3.5 w-full overflow-hidden rounded-control",
                  isInvoiced ? "bg-accent-tint" : "bg-primary-tint"
                )}
                role="progressbar"
                aria-label={`${stage.label}: ${stage.count}`}
                aria-valuenow={stage.count}
                aria-valuemin={0}
                aria-valuemax={maxVal}
              >
                <svg
                  className={cn("block h-3.5 w-full", isInvoiced ? "fill-accent" : "fill-primary")}
                  preserveAspectRatio="none"
                  aria-hidden="true"
                >
                  <rect x="0" y="0" width={`${pct}%`} height="14" rx="4" />
                </svg>
              </div>
              <span className="text-end text-[13px] font-semibold tabular-nums text-ink">
                {stage.count}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}
