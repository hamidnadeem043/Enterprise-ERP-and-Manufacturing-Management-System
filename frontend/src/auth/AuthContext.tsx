import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  apiRequest,
  checkSessionStatus,
  configureApiAuthHandlers,
  ensureCsrfToken,
  logoutSession,
  refreshSessionWithUser,
  setCsrfToken,
  type AuthUserPayload,
} from "../api/client";
import { clearAccessToken, setAccessToken } from "./tokenStore";
import type { UserRole } from "../config/navigation";

export interface AuthUser {
  id: string;
  username: string;
  email: string;
  full_name: string;
  role: UserRole;
  company_code: string;
}

export type AuthStatus = "initializing" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  user: AuthUser | null;
  status: AuthStatus;
  signedOutExplicitly: boolean;
  theme: "light" | "dark";
  lastForbiddenError: ApiError | null;
  clearForbiddenError: () => void;
  toggleTheme: () => void;
  login: (username: string, password: string) => Promise<AuthUser>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function normalizeUser(raw: AuthUserPayload): AuthUser {
  return {
    id: raw.id,
    username: raw.username,
    email: raw.email,
    full_name: raw.full_name,
    role: raw.role as UserRole,
    company_code: raw.company_code,
  };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [status, setStatus] = useState<AuthStatus>("initializing");
  const [signedOutExplicitly, setSignedOutExplicitly] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [lastForbiddenError, setLastForbiddenError] = useState<ApiError | null>(null);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "light" ? "dark" : "light";
      const root = document.documentElement;
      if (next === "dark") {
        root.classList.add("dark");
      } else {
        root.classList.remove("dark");
      }
      return next;
    });
  }, []);

  const clearForbiddenError = useCallback(() => setLastForbiddenError(null), []);

  useEffect(() => {
    configureApiAuthHandlers({
      onUnauthorized: () => {
        clearAccessToken();
        setCsrfToken(null);
        queryClient.clear();
        setUser(null);
        setStatus("unauthenticated");
      },
      onForbidden: (err) => {
        setLastForbiddenError(err);
      },
    });
    return () => configureApiAuthHandlers({});
  }, [queryClient]);

  useEffect(() => {
    let active = true;
    (async () => {
      const hasSession = await checkSessionStatus();
      if (!active) {
        return;
      }
      if (!hasSession) {
        clearAccessToken();
        setUser(null);
        setStatus("unauthenticated");
        return;
      }
      const restored = await refreshSessionWithUser();
      if (!active) {
        return;
      }
      if (!restored) {
        setUser(null);
        setStatus("unauthenticated");
        return;
      }
      try {
        const profile =
          restored.user ??
          (await apiRequest<AuthUserPayload>("/api/v1/accounts/me/"));
        if (!active) {
          return;
        }
        setUser(normalizeUser(profile));
        setStatus("authenticated");
      } catch {
        if (!active) {
          return;
        }
        clearAccessToken();
        setUser(null);
        setStatus("unauthenticated");
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    await ensureCsrfToken();
    const res = await apiRequest<{
      access: string;
      csrf_token?: string;
      user: AuthUserPayload;
    }>("/api/v1/accounts/auth/login/", {
      method: "POST",
      skipAuth: true,
      retryOnUnauthorized: false,
      body: { username, password },
    });
    setAccessToken(res.access);
    if (res.csrf_token) {
      setCsrfToken(res.csrf_token);
    }
    const nextUser = normalizeUser(res.user);
    setSignedOutExplicitly(false);
    setLastForbiddenError(null);
    setUser(nextUser);
    setStatus("authenticated");
    return nextUser;
  }, []);

  const logout = useCallback(async () => {
    setSignedOutExplicitly(true);
    await logoutSession();
    queryClient.clear();
    setLastForbiddenError(null);
    setUser(null);
    setStatus("unauthenticated");
  }, [queryClient]);

  return (
    <AuthContext.Provider
      value={{
        user,
        status,
        signedOutExplicitly,
        theme,
        lastForbiddenError,
        clearForbiddenError,
        toggleTheme,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
