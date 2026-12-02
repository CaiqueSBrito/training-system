import createClient, { type Middleware } from "openapi-fetch";
import { clearCsrfToken, getCsrfToken, setCsrfToken } from "./csrf";
import type { paths } from "./schema";

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const PRE_AUTH_PATHS = new Set(["/api/auth/login", "/api/auth/register"]);
const CONTROL_CHARS_RE = /[\u0000-\u001F\u007F]/;

function resolveBaseUrl(baseUrl?: string): string {
  if (baseUrl) {
    return baseUrl;
  }
  if (
    typeof window !== "undefined" &&
    window.location?.origin &&
    window.location.origin !== "null"
  ) {
    return `${window.location.origin}/api`;
  }
  return "http://localhost/api";
}

function isPreAuthRequest(requestUrl: string): boolean {
  try {
    const parsed = new URL(requestUrl, "http://localhost");
    return PRE_AUTH_PATHS.has(parsed.pathname);
  } catch {
    return false;
  }
}

export async function refreshCsrfToken(baseUrl?: string): Promise<string | null> {
  const target = `${resolveBaseUrl(baseUrl)}/auth/csrf`;
  try {
    const resp = await globalThis.fetch(
      new Request(target, {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
      }),
    );
    if (!resp.ok) {
      if (resp.status === 401) {
        clearCsrfToken();
      }
      return null;
    }
    const body: unknown = await resp.json();
    if (
      typeof body === "object" &&
      body !== null &&
      "csrf_token" in body &&
      typeof (body as { csrf_token: unknown }).csrf_token === "string" &&
      (body as { csrf_token: string }).csrf_token.length > 0
    ) {
      const token = (body as { csrf_token: string }).csrf_token;
      setCsrfToken(token);
      return token;
    }
    return null;
  } catch {
    return null;
  }
}

export async function ensureCsrfToken(baseUrl?: string): Promise<string | null> {
  const existing = getCsrfToken();
  if (existing) {
    return existing;
  }
  return refreshCsrfToken(baseUrl);
}

function createCsrfMiddleware(baseUrl?: string): Middleware {
  return {
    async onRequest({ request }) {
      if (MUTATING_METHODS.has(request.method.toUpperCase()) && !isPreAuthRequest(request.url)) {
        const token = await ensureCsrfToken(baseUrl);
        if (token) {
          request.headers.set("X-CSRF-Token", token);
        }
      }
      return request;
    },
  };
}

export function createApiClient(baseUrl?: string) {
  const resolvedBaseUrl = resolveBaseUrl(baseUrl);
  const client = createClient<paths>({
    baseUrl: resolvedBaseUrl,
    credentials: "same-origin",
    fetch: (input: Request) => globalThis.fetch(input),
  });
  client.use(createCsrfMiddleware(resolvedBaseUrl));
  return client;
}

export const apiClient = createApiClient();

export function readErrorDetail(error: unknown): { code?: string; reason?: string } {
  if (typeof error !== "object" || error === null || !("detail" in error)) {
    return {};
  }
  const detail = (error as { detail: unknown }).detail;
  if (typeof detail === "string") {
    return { code: detail };
  }
  if (typeof detail === "object" && detail !== null) {
    const rec = detail as Record<string, unknown>;
    return {
      code: typeof rec.code === "string" ? rec.code : undefined,
      reason: typeof rec.reason === "string" ? rec.reason : undefined,
    };
  }
  return {};
}

const ALLOWED_NEXT_PREFIXES = ["/documentos", "/chat", "/conta/senha"] as const;

function isAllowedInternalPath(pathname: string): boolean {
  return ALLOWED_NEXT_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

export function sanitizeNextPath(nextPath: string | null, publicOrigin?: string): string {
  if (!nextPath) {
    return "/documentos";
  }
  if (
    CONTROL_CHARS_RE.test(nextPath) ||
    nextPath.includes("\\") ||
    !nextPath.startsWith("/") ||
    nextPath.startsWith("//")
  ) {
    return "/documentos";
  }
  const origin =
    publicOrigin ??
    (typeof window !== "undefined" && window.location?.origin && window.location.origin !== "null"
      ? window.location.origin
      : "http://localhost:3000");
  try {
    const base = new URL(origin);
    const resolved = new URL(nextPath, base);
    if (resolved.origin !== base.origin) {
      return "/documentos";
    }
    const pathname = resolved.pathname;
    if (
      !pathname.startsWith("/") ||
      pathname.startsWith("//") ||
      pathname.startsWith("/\\") ||
      pathname.includes("\\") ||
      CONTROL_CHARS_RE.test(pathname) ||
      !isAllowedInternalPath(pathname)
    ) {
      return "/documentos";
    }
    try {
      const decoded = decodeURIComponent(pathname);
      if (
        decoded.startsWith("//") ||
        decoded.startsWith("/\\") ||
        decoded.includes("\\") ||
        CONTROL_CHARS_RE.test(decoded) ||
        !isAllowedInternalPath(decoded)
      ) {
        return "/documentos";
      }
    } catch {
      return "/documentos";
    }

    const candidate = `${pathname}${resolved.search}${resolved.hash}`;
    if (CONTROL_CHARS_RE.test(candidate) || candidate.includes("\\")) {
      return "/documentos";
    }
    // Segunda resolução equivalente à do roteador Next para garantir preservação de origem.
    const reparsed = new URL(candidate, base);
    if (
      reparsed.origin !== base.origin ||
      !reparsed.pathname.startsWith("/") ||
      reparsed.pathname.startsWith("//") ||
      reparsed.pathname.startsWith("/\\") ||
      !isAllowedInternalPath(reparsed.pathname)
    ) {
      return "/documentos";
    }
    return candidate;
  } catch {
    return "/documentos";
  }
}
