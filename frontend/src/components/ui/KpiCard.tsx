import { cn } from "../../lib/format";

export type KpiCardTone = "default" | "warning" | "brand";

export interface KpiCardProps {
  label: string;
  value: string | number;
  subtitle: string;
  tone?: KpiCardTone;
  className?: string;
}

export function KpiCard({
  label,
  value,
  subtitle,
  tone = "default",
  className,
}: KpiCardProps) {
  const isWarning = tone === "warning";
  const isBrand = tone === "brand";

  return (
    <section
      className={cn(
        "rounded-panel border p-4",
        isWarning
          ? "bg-warning-card border-warning-card-border"
          : "bg-surface border-border",
        className
      )}
      aria-label={label}
    >
      <p
        className={cn(
          "m-0 text-[13px] font-medium leading-snug",
          isWarning ? "text-warning-text" : "text-ink-secondary"
        )}
      >
        {label}
      </p>
      <p
        className={cn(
          "mt-2 mb-1 text-[24px] font-semibold leading-tight tracking-tight tabular-nums",
          isWarning
            ? "text-warning-text"
            : isBrand
              ? "text-primary-text"
              : "text-ink"
        )}
      >
        {value}
      </p>
      <p
        className={cn(
          "m-0 text-[12px] leading-snug truncate",
          isWarning ? "text-warning-text" : "text-ink-secondary"
        )}
        title={subtitle}
      >
        {subtitle}
      </p>
    </section>
  );
}
