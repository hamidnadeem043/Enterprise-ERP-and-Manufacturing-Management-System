import type { ReactNode } from "react";
import { Inbox } from "lucide-react";

export interface EmptyStateProps {
  title: string;
  description: string;
  action?: ReactNode;
  icon?: ReactNode;
}

export function EmptyState({ title, description, action, icon }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center rounded-panel border border-border bg-surface px-6 py-10 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-panel bg-surface-subtle text-ink-secondary">
        {icon ?? <Inbox className="h-5 w-5" aria-hidden="true" />}
      </div>
      <h3 className="m-0 text-[16px] font-semibold text-ink">{title}</h3>
      <p className="mt-1 mb-0 max-w-md text-[13px] text-ink-secondary">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
