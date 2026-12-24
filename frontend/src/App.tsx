import { lazy, Suspense, useState, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { ApiError } from "./api/client";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { AppShell } from "./components/layout/AppShell";
import { FeedbackProvider } from "./components/ui/FeedbackContext";
import { KpiRowSkeleton, TableSkeleton } from "./components/ui/Skeleton";
import type { UserRole } from "./config/navigation";

const LoginPage = lazy(() => import("./pages/LoginPage"));
const AccessDeniedPage = lazy(() => import("./pages/AccessDeniedPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const CustomersPage = lazy(() => import("./pages/CustomersPage"));
const SalesOrdersPage = lazy(() => import("./pages/SalesOrdersPage"));
const SalesOrderDetailPage = lazy(() => import("./pages/SalesOrderDetailPage"));
const StockPage = lazy(() => import("./pages/StockPage"));
const ProcurementPage = lazy(() => import("./pages/ProcurementPage"));
const InvoicesPage = lazy(() => import("./pages/InvoicesPage"));
const WorkOrdersPage = lazy(() => import("./pages/WorkOrdersPage"));
const JournalEntriesPage = lazy(() => import("./pages/JournalEntriesPage"));
const FinanceReportsPage = lazy(() => import("./pages/FinanceReportsPage"));
const UsersAuditPage = lazy(() => import("./pages/UsersAuditPage"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (failureCount, error) => {
        if (error instanceof ApiError && [400, 401, 403, 404, 409, 429].includes(error.status)) {
          return false;
        }
        return failureCount < 1;
      },
    },
  },
});

function PageLoadingFallback() {
  return (
    <div className="space-y-6 p-2">
      <KpiRowSkeleton count={4} />
      <TableSkeleton rows={4} cols={4} />
    </div>
  );
}

function AuthenticatedLayout({ children }: { children: ReactNode }) {
  const { user, status, signedOutExplicitly, logout, theme, toggleTheme } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchInput, setSearchInput] = useState("");

  if (status === "initializing") {
    return (
      <main className="mx-auto max-w-5xl p-6">
        <PageLoadingFallback />
      </main>
    );
  }

  if (status === "unauthenticated" || !user) {
    return (
      <Navigate
        to="/login"
        replace
        state={signedOutExplicitly ? null : { from: location.pathname + location.search }}
      />
    );
  }

  return (
    <AppShell
      user={{ username: user.username, full_name: user.full_name, role: user.role }}
      searchQuery={searchInput}
      onSearchChange={setSearchInput}
      onSearchSubmit={(val) => {
        const trimmed = val.trim();
        if (trimmed.length >= 2) {
          navigate(`/?q=${encodeURIComponent(trimmed)}`);
        }
      }}
      onLogout={() => {
        void logout();
      }}
      theme={theme}
      onToggleTheme={toggleTheme}
    >
      <Suspense fallback={<PageLoadingFallback />}>{children}</Suspense>
    </AppShell>
  );
}

function RoleGate({
  roles,
  children,
}: {
  roles: readonly UserRole[];
  children: ReactNode;
}) {
  const { user } = useAuth();
  if (!user || !roles.includes(user.role)) {
    return <AccessDeniedPage />;
  }
  return <>{children}</>;
}

const ALL_ROLES: readonly UserRole[] = [
  "sales",
  "warehouse",
  "procurement",
  "production",
  "finance",
  "manager",
  "admin",
];

function AppRoutes() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto max-w-md p-6">
          <KpiRowSkeleton count={1} />
        </main>
      }
    >
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          path="/"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={ALL_ROLES}>
                <DashboardPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/sales/orders"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={["sales", "warehouse", "finance", "manager", "admin"]}>
                <SalesOrdersPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/sales/orders/:id"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={["sales", "warehouse", "finance", "manager", "admin"]}>
                <SalesOrderDetailPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/sales/customers"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={["sales", "finance", "manager", "admin"]}>
                <CustomersPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/inventory/stock"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={ALL_ROLES}>
                <StockPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/procurement/requisitions"
          element={
            <AuthenticatedLayout>
              <RoleGate
                roles={["warehouse", "procurement", "production", "finance", "manager", "admin"]}
              >
                <ProcurementPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/manufacturing/work-orders"
          element={
            <AuthenticatedLayout>
              <RoleGate
                roles={["warehouse", "procurement", "production", "finance", "manager", "admin"]}
              >
                <WorkOrdersPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/finance/invoices"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={["finance", "manager", "admin"]}>
                <InvoicesPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/finance/journals"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={["finance", "manager", "admin"]}>
                <JournalEntriesPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/finance/reports"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={["finance", "manager", "admin"]}>
                <FinanceReportsPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/admin/users"
          element={
            <AuthenticatedLayout>
              <RoleGate roles={["manager", "admin"]}>
                <UsersAuditPage />
              </RoleGate>
            </AuthenticatedLayout>
          }
        />
        <Route
          path="/access-denied"
          element={
            <AuthenticatedLayout>
              <AccessDeniedPage />
            </AuthenticatedLayout>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <FeedbackProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </FeedbackProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
