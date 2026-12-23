import { History } from "lucide-react";
import { formatDateTime } from "../../lib/format";
import { EmptyState } from "./EmptyState";

export interface AuditTimelineItem {
  id: string;
  actor_username: string;
  actor_role: string;
  action: string;
  before_values: Record<string, unknown>;
  after_values: Record<string, unknown>;
  trace_id: string;
  created_at: string;
}

export interface AuditTimelineProps {
  entries: AuditTimelineItem[];
}

export function AuditTimeline({ entries }: AuditTimelineProps) {
  if (entries.length === 0) {
    return (
      <EmptyState
        title="No activity recorded"
        description="Immutable audit log entries appear here when state changes occur."
        icon={<History className="h-5 w-5" aria-hidden="true" />}
      />
    );
  }

  return (
    <ol className="m-0 list-none space-y-3 p-0" aria-label="Activity timeline">
      {entries.map((entry) => {
        const afterPairs = Object.entries(entry.after_values ?? {});
        return (
          <li
            key={entry.id}
            className="rounded-panel border border-border bg-surface p-3.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[13px] font-semibold text-ink">
                  {entry.action}
                </span>
                <span className="text-[12px] text-ink-secondary">
                  by {entry.actor_username || "system"} ({entry.actor_role || "system"})
                </span>
              </div>
              <span className="text-[12px] text-ink-secondary">
                {formatDateTime(entry.created_at)}
              </span>
            </div>
            {afterPairs.length > 0 && (
              <dl className="mt-2 mb-0 flex flex-wrap gap-x-4 gap-y-1 text-[12px]">
                {afterPairs.map(([k, v]) => (
                  <div key={k} className="flex items-center gap-1">
                    <dt className="text-ink-secondary">{k}:</dt>
                    <dd className="m-0 font-mono text-ink">{String(v)}</dd>
                  </div>
                ))}
              </dl>
            )}
            <p className="mt-1.5 mb-0 font-mono text-[11px] text-ink-secondary">
              trace_id: {entry.trace_id}
            </p>
          </li>
        );
      })}
    </ol>
  );
}
