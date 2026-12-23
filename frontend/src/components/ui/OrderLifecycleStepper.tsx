import { CheckCircle2, Circle, Clock, XCircle } from "lucide-react";
import { cn, formatDateTime } from "../../lib/format";

export type StepperState = "completed" | "current" | "pending" | "cancelled";

export interface LifecycleStageItem {
  key: string;
  label: string;
  state: StepperState;
  reference: string | null;
  timestamp: string | null;
}

export interface OrderLifecycleStepperProps {
  stages: LifecycleStageItem[];
}

export function OrderLifecycleStepper({ stages }: OrderLifecycleStepperProps) {
  return (
    <section
      aria-label="Order-to-cash progress"
      className="rounded-panel border border-border bg-surface p-4"
    >
      <p className="mt-0 mb-3 text-[12px] font-semibold uppercase tracking-wider text-ink-secondary">
        Order-to-Cash Progress
      </p>
      <ol className="m-0 grid list-none grid-cols-1 gap-3 p-0 md:grid-cols-5">
        {stages.map((stage) => {
          const isCompleted = stage.state === "completed";
          const isCurrent = stage.state === "current";
          const isCancelled = stage.state === "cancelled";

          return (
            <li
              key={stage.key}
              className={cn(
                "flex flex-col gap-1 rounded-control border p-3",
                isCompleted && "border-success/30 bg-success-tint/50",
                isCurrent && "border-primary/40 bg-primary-tint/50",
                isCancelled && "border-danger/30 bg-danger-tint/40",
                stage.state === "pending" && "border-border bg-canvas"
              )}
            >
              <div className="flex items-center gap-2">
                {isCompleted && (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-success-text" aria-hidden="true" />
                )}
                {isCurrent && (
                  <Clock className="h-4 w-4 shrink-0 text-primary-text" aria-hidden="true" />
                )}
                {isCancelled && (
                  <XCircle className="h-4 w-4 shrink-0 text-danger-text" aria-hidden="true" />
                )}
                {stage.state === "pending" && (
                  <Circle className="h-4 w-4 shrink-0 text-ink-secondary" aria-hidden="true" />
                )}
                <span className="text-[13px] font-semibold text-ink">{stage.label}</span>
              </div>
              <span className="font-mono text-[12px] text-ink-secondary">
                {stage.reference ?? (isCancelled ? "Cancelled" : isCurrent ? "In progress" : "Pending")}
              </span>
              {stage.timestamp && (
                <span className="text-[11px] text-ink-secondary">
                  {formatDateTime(stage.timestamp)}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
