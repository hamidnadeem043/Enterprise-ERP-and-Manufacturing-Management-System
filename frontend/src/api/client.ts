import {
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "../auth/tokenStore";
import type { paths } from "./schema";

export type ApiPaths = paths;

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    trace_id?: string;
    details?: unknown;
  };
  detail?: string;
  trace_id?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly traceId?: string;
  readonly details?: unknown;

  constructor(options: {
    status: number;
    code: string;
    message: string;
    traceId?: string;
    details?: unknown;
  }) {
    super(options.message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.traceId = options.traceId;
    this.details = options.details;
  }
}

export interface AuthHandlers {
  onUnauthorized?: () => void;
  onForbidden?: (error: ApiError) => void;
}

let handlers: AuthHandlers = {};
let inflightRefresh: Promise<string | null> | null = null;

export function configureApiAuthHandlers(nextHandlers: AuthHandlers): void {
  handlers = nextHandlers;
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined" || !document.cookie) {
    return null;
  }
  const encodedPrefix = `${encodeURIComponent(name)}=`;
  const parts = document.cookie.split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(encodedPrefix)) {
      return decodeURIComponent(trimmed.slice(encodedPrefix.length));
    }
  }
  return null;
}

export async function ensureCsrfToken(): Promise<string> {
  const existing = readCookie("csrftoken");
  if (existing) {
    return existing;
  }
  const resp = await fetch("/api/v1/accounts/auth/csrf/", {
    method: "GET",
    credentials: "same-origin",
  });
  if (resp.ok) {
    const data = (await resp.json().catch(() => ({}))) as { csrfToken?: string };
    if (data.csrfToken) {
      return data.csrfToken;
    }
  }
  return readCookie("csrftoken") ?? "";
}

async function parseErrorResponse(resp: Response): Promise<ApiError> {
  const headerTrace = resp.headers.get("X-Trace-ID") ?? undefined;
  let body: ApiErrorPayload = {};
  try {
    body = (await resp.json()) as ApiErrorPayload;
  } catch {
    body = {};
  }
  const errObj = body.error;
  return new ApiError({
    status: resp.status,
    code: errObj?.code ?? `http_${resp.status}`,
    message: errObj?.message ?? body.detail ?? (resp.statusText || "Request failed"),
    traceId: errObj?.trace_id ?? body.trace_id ?? headerTrace,
    details: errObj?.details,
  });
}

export async function refreshAccessToken(): Promise<string | null> {
  if (inflightRefresh) {
    return inflightRefresh;
  }
  inflightRefresh = (async () => {
    try {
      const csrfToken = await ensureCsrfToken();
      const resp = await fetch("/api/v1/accounts/auth/refresh/", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRFToken": csrfToken } : {}),
        },
        body: JSON.stringify({}),
      });
      if (!resp.ok) {
        clearAccessToken();
        return null;
      }
      const data = (await resp.json()) as { access?: string };
      if (!data.access) {
        clearAccessToken();
        return null;
      }
      setAccessToken(data.access);
      return data.access;
    } catch {
      clearAccessToken();
      return null;
    } finally {
      inflightRefresh = null;
    }
  })();
  return inflightRefresh;
}

export interface ApiRequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  skipAuth?: boolean;
  retryOnUnauthorized?: boolean;
}

const AUTH_NO_REFRESH_PATHS = new Set([
  "/api/v1/accounts/auth/login/",
  "/api/v1/accounts/auth/refresh/",
  "/api/v1/accounts/auth/csrf/",
]);

export async function apiRequest<TResponse>(
  path: string,
  options: ApiRequestOptions = {}
): Promise<TResponse> {
  const {
    body,
    skipAuth = false,
    retryOnUnauthorized = true,
    headers: customHeaders,
    method = "GET",
    ...rest
  } = options;

  const headers = new Headers(customHeaders);
  if (body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!skipAuth) {
    const token = getAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  const doFetch = () =>
    fetch(path, {
      ...rest,
      method,
      credentials: "same-origin",
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

  let resp = await doFetch();

  if (
    resp.status === 401 &&
    !skipAuth &&
    retryOnUnauthorized &&
    !AUTH_NO_REFRESH_PATHS.has(path)
  ) {
    const nextToken = await refreshAccessToken();
    if (nextToken) {
      headers.set("Authorization", `Bearer ${nextToken}`);
      resp = await doFetch();
    } else {
      clearAccessToken();
      handlers.onUnauthorized?.();
      throw await parseErrorResponse(resp);
    }
  }

  if (!resp.ok) {
    const apiErr = await parseErrorResponse(resp);
    if (resp.status === 401) {
      clearAccessToken();
      handlers.onUnauthorized?.();
    } else if (resp.status === 403) {
      handlers.onForbidden?.(apiErr);
    }
    throw apiErr;
  }

  if (resp.status === 204) {
    return undefined as TResponse;
  }
  return (await resp.json()) as TResponse;
}

export async function logoutSession(): Promise<void> {
  const csrfToken = await ensureCsrfToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(csrfToken ? { "X-CSRFToken": csrfToken } : {}),
  };
  const token = getAccessToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  try {
    await fetch("/api/v1/accounts/auth/logout/", {
      method: "POST",
      credentials: "same-origin",
      headers,
      body: JSON.stringify({}),
    });
  } finally {
    clearAccessToken();
  }
}

/**
 * Helper type to extract JSON 200 response payload for an OpenAPI path.
 */
export type JsonGetResponse<P extends keyof paths> = paths[P] extends {
  get: { responses: { 200: { content: { "application/json": infer R } } } };
}
  ? R
  : unknown;

export type JsonPostResponse<P extends keyof paths> = paths[P] extends {
  post: { responses: { 200: { content: { "application/json": infer R } } } };
}
  ? R
  : paths[P] extends {
        post: { responses: { 201: { content: { "application/json": infer R } } } };
      }
    ? R
    : unknown;
