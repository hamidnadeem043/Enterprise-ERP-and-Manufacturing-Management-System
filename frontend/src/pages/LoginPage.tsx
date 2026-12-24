import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Lock } from "lucide-react";
import { useForm } from "react-hook-form";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Button } from "../components/ui/Button";
import { Field, Panel, TextInput } from "../components/ui/FormControls";
import { TraceErrorBanner } from "../components/ui/TraceErrorBanner";

const loginSchema = z.object({
  username: z.string().trim().min(1, "Username is required."),
  password: z.string().min(1, "Password is required."),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [serverError, setServerError] = useState<ApiError | null>(null);

  const fromPath =
    (location.state as { from?: string } | null)?.from &&
    (location.state as { from?: string }).from !== "/login"
      ? (location.state as { from: string }).from
      : "/";

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: "", password: "" },
  });

  if (user) {
    return <Navigate to={fromPath} replace />;
  }

  const onSubmit = async (values: LoginFormValues) => {
    setServerError(null);
    try {
      await login(values.username, values.password);
      navigate(fromPath, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setServerError(err);
      } else {
        setServerError(
          new ApiError({
            status: 500,
            code: "login_failed",
            message: "Unable to sign in right now. Please try again.",
          })
        );
      }
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas p-6 text-ink">
      <div className="w-full max-w-md space-y-6">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-control bg-sidebar-bg text-white">
            <Lock className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h1 className="m-0 text-xl font-semibold text-page-title">
              Apex Timber & Furniture ERP
            </h1>
            <p className="mt-0.5 mb-0 text-xs text-ink-secondary">
              Sign in with your assigned operational account
            </p>
          </div>
        </div>

        <Panel>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
            {serverError && (
              <TraceErrorBanner
                code={serverError.code}
                message={serverError.message}
                traceId={serverError.traceId}
              />
            )}

            <Field
              id="login-username"
              label="Username"
              required
              error={errors.username?.message}
            >
              <TextInput
                id="login-username"
                autoComplete="username"
                autoFocus
                placeholder="e.g. dev_sales"
                {...register("username")}
              />
            </Field>

            <Field
              id="login-password"
              label="Password"
              required
              error={errors.password?.message}
            >
              <TextInput
                id="login-password"
                type="password"
                autoComplete="current-password"
                {...register("password")}
              />
            </Field>

            <Button
              type="submit"
              variant="primary"
              loading={isSubmitting}
              className="w-full"
            >
              Sign in
            </Button>
          </form>
        </Panel>
      </div>
    </main>
  );
}
