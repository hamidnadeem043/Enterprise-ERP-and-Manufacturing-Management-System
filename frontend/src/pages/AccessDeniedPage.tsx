import { ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Button } from "../components/ui/Button";
import { PageHeader, Panel } from "../components/ui/FormControls";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";

export default function AccessDeniedPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { lastForbiddenError, clearForbiddenError, user } = useAuth();

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("common.accessDeniedTitle")}
        subtitle={`Signed in as ${user?.full_name ?? "current user"} (${user?.role ?? "guest"})`}
      />

      <Panel>
        <div className="flex flex-col items-start gap-4">
          <div className="flex items-center gap-3 text-danger-text">
            <ShieldAlert className="h-6 w-6 shrink-0" aria-hidden="true" />
            <p className="m-0 text-sm font-medium text-ink">
              {t("common.accessDeniedBody")}
            </p>
          </div>

          {lastForbiddenError && (
            <div className="w-full">
              <TraceErrorBanner
                code={lastForbiddenError.code}
                message={lastForbiddenError.message}
                traceId={lastForbiddenError.traceId}
              />
            </div>
          )}

          <Button
            variant="secondary"
            onClick={() => {
              clearForbiddenError();
              navigate("/");
            }}
          >
            Return to Dashboard
          </Button>
        </div>
      </Panel>
    </div>
  );
}
