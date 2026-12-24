import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { ConfirmDialog } from "./ConfirmDialog";
import { ToastRegion, type ToastMessage } from "./ToastRegion";

export interface ConfirmOptions {
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  onConfirm: () => Promise<void> | void;
}

interface FeedbackContextValue {
  pushToast: (toast: Omit<ToastMessage, "id">) => void;
  confirmAction: (options: ConfirmOptions) => void;
}

const FeedbackContext = createContext<FeedbackContextValue | null>(null);

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const [confirmState, setConfirmState] = useState<ConfirmOptions | null>(null);
  const [confirmLoading, setConfirmLoading] = useState(false);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const pushToast = useCallback(
    (toast: Omit<ToastMessage, "id">) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev.slice(-3), { ...toast, id }]);
      setTimeout(() => {
        dismissToast(id);
      }, 4500);
    },
    [dismissToast]
  );

  const confirmAction = useCallback((options: ConfirmOptions) => {
    setConfirmState(options);
  }, []);

  const handleConfirm = async () => {
    if (!confirmState) {
      return;
    }
    setConfirmLoading(true);
    try {
      await confirmState.onConfirm();
    } catch {
      // Caller handles surfacing errors (e.g., error toast); close dialog cleanly.
    } finally {
      setConfirmLoading(false);
      setConfirmState(null);
    }
  };

  return (
    <FeedbackContext.Provider value={{ pushToast, confirmAction }}>
      {children}
      <ToastRegion toasts={toasts} onDismiss={dismissToast} />
      {confirmState && (
        <ConfirmDialog
          open={true}
          onOpenChange={(open) => {
            if (!open && !confirmLoading) {
              setConfirmState(null);
            }
          }}
          title={confirmState.title}
          description={confirmState.description}
          confirmLabel={confirmState.confirmLabel}
          cancelLabel={confirmState.cancelLabel}
          destructive={confirmState.destructive}
          loading={confirmLoading}
          onConfirm={handleConfirm}
        />
      )}
    </FeedbackContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useFeedback(): FeedbackContextValue {
  const ctx = useContext(FeedbackContext);
  if (!ctx) {
    throw new Error("useFeedback must be used inside FeedbackProvider.");
  }
  return ctx;
}
