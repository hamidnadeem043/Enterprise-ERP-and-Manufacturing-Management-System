import { useState } from "react";
import { AlertCircle, Check, Copy, RotateCcw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "./Button";

export interface TraceErrorBannerProps {
  message: string;
  code?: string;
  traceId?: string;
  onRetry?: () => void;
}

export function TraceErrorBanner({
  message,
  code,
  traceId,
  onRetry,
}: TraceErrorBannerProps) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    if (!traceId || !navigator.clipboard) {
      return;
    }
    navigator.clipboard.writeText(traceId).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  };

  return (
    <div
      role="alert"
      className="flex flex-wrap items-start justify-between gap-3 rounded-panel border border-danger/30 bg-danger-tint p-4 text-danger-text"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <div className="space-y-1">
          <p className="m-0 text-[14px] font-medium">{message}</p>
          {(code || traceId) && (
            <div className="flex flex-wrap items-center gap-3 text-[12px]">
              {code && <span className="font-mono">{code}</span>}
              {traceId && (
                <span className="inline-flex items-center gap-1.5 font-mono">
                  <span>
                    {t("common.traceId")}: {traceId}
                  </span>
                  <button
                    type="button"
                    onClick={handleCopy}
                    aria-label={t("common.copyTraceId")}
                    className="inline-flex items-center gap-1 rounded-control px-1.5 py-0.5 hover:bg-surface/40 cursor-pointer"
                  >
                    {copied ? (
                      <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    ) : (
                      <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    <span>{copied ? t("common.copied") : ""}</span>
                  </button>
                </span>
              )}
            </div>
          )}
        </div>
      </div>
      {onRetry && (
        <Button
          variant="secondary"
          size="sm"
          icon={<RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />}
          onClick={onRetry}
        >
          {t("common.retry")}
        </Button>
      )}
    </div>
  );
}
