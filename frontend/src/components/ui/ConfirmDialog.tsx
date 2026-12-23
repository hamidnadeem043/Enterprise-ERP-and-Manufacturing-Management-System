import * as Dialog from "@radix-ui/react-dialog";
import { AlertTriangle, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "./Button";

export interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  loading?: boolean;
  onConfirm: () => void;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  cancelLabel,
  destructive = false,
  loading = false,
  onConfirm,
}: ConfirmDialogProps) {
  const { t } = useTranslation();

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-sidebar-bg/50" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[92vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-panel border border-border bg-surface p-6 shadow-overlay">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              {destructive && (
                <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-danger-tint text-danger-text">
                  <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                </div>
              )}
              <div>
                <Dialog.Title className="m-0 text-[16px] font-semibold text-ink">
                  {title}
                </Dialog.Title>
                <Dialog.Description className="mt-1.5 mb-0 text-[14px] leading-relaxed text-ink-secondary">
                  {description}
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label={t("common.cancel")}
                className="rounded-control p-1 text-ink-secondary hover:bg-surface-subtle hover:text-ink cursor-pointer"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>
          <div className="mt-6 flex items-center justify-end gap-2">
            <Button
              variant="secondary"
              disabled={loading}
              onClick={() => onOpenChange(false)}
            >
              {cancelLabel ?? t("common.cancel")}
            </Button>
            <Button
              variant={destructive ? "danger" : "primary"}
              loading={loading}
              onClick={onConfirm}
            >
              {confirmLabel ?? t("common.confirm")}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
