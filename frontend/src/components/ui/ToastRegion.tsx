import { AlertCircle, CheckCircle2, X } from "lucide-react";

export interface ToastMessage {
  id: string;
  tone: "success" | "error";
  title: string;
  detail?: string;
}

export interface ToastRegionProps {
  toasts: ToastMessage[];
  onDismiss: (id: string) => void;
}

export function ToastRegion({ toasts, onDismiss }: ToastRegionProps) {
  if (toasts.length === 0) {
    return null;
  }
  return (
    <div
      aria-live="polite"
      className="fixed bottom-4 end-4 z-50 flex w-80 max-w-[90vw] flex-col gap-2"
    >
      {toasts.map((toast) => {
        const isSuccess = toast.tone === "success";
        return (
          <div
            key={toast.id}
            role="status"
            className={
              isSuccess
                ? "flex items-start justify-between gap-2 rounded-panel border border-success/30 bg-success-tint p-3 text-success-text shadow-overlay"
                : "flex items-start justify-between gap-2 rounded-panel border border-danger/30 bg-danger-tint p-3 text-danger-text shadow-overlay"
            }
          >
            <div className="flex items-start gap-2">
              {isSuccess ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              ) : (
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              )}
              <div>
                <p className="m-0 text-[13px] font-semibold">{toast.title}</p>
                {toast.detail && <p className="mt-0.5 mb-0 text-[12px]">{toast.detail}</p>}
              </div>
            </div>
            <button
              type="button"
              onClick={() => onDismiss(toast.id)}
              aria-label="Dismiss notification"
              className="rounded-control p-0.5 hover:bg-surface/40 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
