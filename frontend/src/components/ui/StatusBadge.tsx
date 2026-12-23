import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Info,
} from "lucide-react";
import { cn } from "../../lib/format";

export type BadgeSeverity = "info" | "success" | "warning" | "danger" | "neutral";

export interface StatusBadgeProps {
  label: string;
  severity?: BadgeSeverity;
  className?: string;
}

const SEVERITY_STYLES: Record<BadgeSeverity, string> = {
  info: "bg-primary-tint text-primary-text border-primary/20",
  success: "bg-success-tint text-success-text border-success/25",
  warning: "bg-warning-tint text-warning-text border-warning-card-border",
  danger: "bg-danger-tint text-danger-text border-danger/25",
  neutral: "bg-surface-subtle text-ink-secondary border-border",
};

const SEVERITY_ICONS: Record<BadgeSeverity, typeof Info> = {
  info: Clock,
  success: CheckCircle2,
  warning: AlertTriangle,
  danger: AlertCircle,
  neutral: Info,
};

export function StatusBadge({ label, severity = "neutral", className }: StatusBadgeProps) {
  const Icon = SEVERITY_ICONS[severity];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-control border px-2.5 py-0.5 text-[12px] font-medium whitespace-nowrap",
        SEVERITY_STYLES[severity],
        className
      )}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
