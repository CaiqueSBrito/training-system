import createClient, { type Middleware } from "openapi-fetch";
import { getCsrfToken } from "./csrf";
import type { paths } from "./schema";

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

const csrfMiddleware: Middleware = {
  onRequest({ request }) {
    if (MUTATING_METHODS.has(request.method.toUpperCase())) {
      const token = getCsrfToken();
      if (token) {
        request.headers.set("X-CSRF-Token", token);
      }
    }
    return request;
  },
};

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

export function createApiClient(baseUrl?: string) {
  const client = createClient<paths>({
    baseUrl: resolveBaseUrl(baseUrl),
    credentials: "same-origin",
    fetch: (input: Request) => globalThis.fetch(input),
  });
  client.use(csrfMiddleware);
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

export function sanitizeNextPath(nextPath: string | null): string {
  if (!nextPath || !nextPath.startsWith("/") || nextPath.startsWith("//")) {
    return "/documentos";
  }
  return nextPath;
}
