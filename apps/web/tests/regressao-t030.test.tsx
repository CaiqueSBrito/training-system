/**
 * T-030 R2: testes de regressão dos achados F1–F6, S1–S4 e cabeçalhos de segurança.
 * Escritos antes das correções no código de produto.
 */

import { execFileSync } from "node:child_process";
import http from "node:http";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import nextConfig from "../next.config";
import { sanitizeNextPath } from "../src/api/client";
import { clearCsrfToken, getCsrfToken, setCsrfToken } from "../src/api/csrf";
import { GET as proxyGet, POST as proxyPost } from "../src/app/api/[...path]/route";
import { AccountHeader } from "../src/components/auth/AccountHeader";
import { ChangePasswordForm } from "../src/components/auth/ChangePasswordForm";
import { PublicOnlyShell } from "../src/components/auth/PublicOnlyShell";

const here = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(here, "..");

const replaceMock = vi.fn();
let currentSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: replaceMock,
    refresh: vi.fn(),
  }),
  useSearchParams: () => currentSearchParams,
  usePathname: () => "/entrar",
}));

beforeEach(() => {
  replaceMock.mockReset();
  currentSearchParams = new URLSearchParams();
  clearCsrfToken();
});

afterEach(() => {
  vi.restoreAllMocks();
  delete process.env.TRAINING_API_ORIGIN;
  delete process.env.TRAINING_PUBLIC_ORIGIN;
  delete process.env.TRAINING_PROXY_MAX_BODY_BYTES;
});

function startMockUpstream(
  handler: (req: http.IncomingMessage, res: http.ServerResponse) => void,
): Promise<{ server: http.Server; origin: string }> {
  return new Promise((resolve, reject) => {
    const server = http.createServer(handler);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      if (!addr || typeof addr === "string") {
        reject(new Error("Endereço inválido"));
        return;
      }
      resolve({ server, origin: `http://127.0.0.1:${addr.port}` });
    });
    server.on("error", reject);
  });
}

function closeServer(server: http.Server): Promise<void> {
  return new Promise((resolve) => server.close(() => resolve()));
}

describe("F6/S3 — Sanitização de retorno pós-login (sanitizeNextPath)", () => {
  it("rejeita barra invertida, URL externa, protocol-relative, controles e normalização de segmentos", () => {
    const origem = "https://training.example";
    const maliciosos = [
      "/\\example.org",
      "//example.org",
      "https://example.org/conta",
      "javascript:alert(1)",
      "/documentos\r\nSet-Cookie: a=1",
      "/documentos\u0000/x",
      "/\t/example.org",
      "/a/..//example.org",
      "/.//example.org",
      "/..//example.org",
      "/a/%2e%2e//example.org",
      "/./\\example.org",
      "%2F%2Fexample.org",
      "/%2F%2Fexample.org",
      "%5Cexample.org",
      "/%5Cexample.org",
      "/a/b/../../..//example.org",
      "/externo",
      "/documentos2",
      "/conta",
    ];

    for (const entrada of maliciosos) {
      const saida = sanitizeNextPath(entrada, origem);
      expect(saida, `entrada=${JSON.stringify(entrada)}`).toBe("/documentos");
      expect(new URL(saida, origem).origin).toBe(origem);
    }
  });

  it("preserva caminhos relativos internos seguros normalizados mantendo a origem", () => {
    const origem = "https://training.example";
    expect(sanitizeNextPath("/documentos", origem)).toBe("/documentos");
    expect(sanitizeNextPath("/chat", origem)).toBe("/chat");
    expect(sanitizeNextPath("/conta/senha?aba=1#form", origem)).toBe("/conta/senha?aba=1#form");
    expect(sanitizeNextPath("/a/../documentos?ok=1", origem)).toBe("/documentos?ok=1");
  });
});

describe("F1/S1, F3/S2, F4 — Proxy /api/[...path]/route.ts", () => {
  it("F1/S1: recusa com 413 antes de encaminhar quando Content-Length excede o teto", async () => {
    let upstreamChamado = false;
    const { server, origin } = await startMockUpstream((_req, res) => {
      upstreamChamado = true;
      res.writeHead(200);
      res.end("ok");
    });

    try {
      process.env.TRAINING_API_ORIGIN = origin;
      process.env.TRAINING_PUBLIC_ORIGIN = "http://localhost:3100";
      process.env.TRAINING_PROXY_MAX_BODY_BYTES = "64";

      const req = new NextRequest("http://localhost:3100/api/documents", {
        method: "POST",
        headers: {
          "content-type": "text/plain",
          "content-length": "128",
        },
        body: "a".repeat(128),
      });

      const res = await proxyPost(req, { params: Promise.resolve({ path: ["documents"] }) });
      expect(res.status).toBe(413);
      expect(upstreamChamado).toBe(false);
    } finally {
      await closeServer(server);
    }
  });

  it("F1/S1: recusa com 413 quando stream sem Content-Length excede o teto", async () => {
    const { server, origin } = await startMockUpstream((req, res) => {
      req.resume();
      req.on("end", () => {
        res.writeHead(200);
        res.end("ok");
      });
    });

    try {
      process.env.TRAINING_API_ORIGIN = origin;
      process.env.TRAINING_PUBLIC_ORIGIN = "http://localhost:3100";
      process.env.TRAINING_PROXY_MAX_BODY_BYTES = "32";

      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(new TextEncoder().encode("12345678901234567890"));
          controller.enqueue(new TextEncoder().encode("12345678901234567890"));
          controller.close();
        },
      });

      const req = new NextRequest("http://localhost:3100/api/documents", {
        method: "POST",
        headers: { "content-type": "application/octet-stream" },
        body: stream,
        duplex: "half",
      });

      const res = await proxyPost(req, { params: Promise.resolve({ path: ["documents"] }) });
      expect(res.status).toBe(413);
    } finally {
      await closeServer(server);
    }
  });

  it("F3/S2 e F4: descarta Host/X-Forwarded-*/Forwarded do cliente e remove cabeçalhos de Connection nas duas direções", async () => {
    let headersRecebidos: http.IncomingHttpHeaders = {};
    const { server, origin } = await startMockUpstream((req, res) => {
      headersRecebidos = req.headers;
      res.writeHead(200, {
        "content-type": "application/json",
        connection: "x-upstream-hop",
        "x-upstream-hop": "nao-repassar",
        "x-seguro": "manter",
      });
      res.end(JSON.stringify({ ok: true }));
    });

    try {
      process.env.TRAINING_API_ORIGIN = origin;
      process.env.TRAINING_PUBLIC_ORIGIN = "https://app.example.com:8443";

      const req = new NextRequest("http://localhost:3100/api/users/me", {
        method: "GET",
        headers: {
          host: "atacante.evil",
          "x-forwarded-for": "198.51.100.99",
          "x-forwarded-host": "atacante.evil",
          "x-forwarded-proto": "http",
          forwarded: "for=198.51.100.99;host=atacante.evil",
          connection: "x-cliente-hop, keep-alive",
          "x-cliente-hop": "segredo-interno",
        },
      });

      const res = await proxyGet(req, { params: Promise.resolve({ path: ["users", "me"] }) });
      expect(res.status).toBe(200);

      // F3/S2: autoridade e proto vêm de TRAINING_PUBLIC_ORIGIN; X-Forwarded-For forjado não passa.
      expect(headersRecebidos["host"]).toBe("app.example.com:8443");
      expect(headersRecebidos["x-forwarded-proto"]).toBe("https");
      expect(headersRecebidos["x-forwarded-for"]).not.toBe("198.51.100.99");
      expect(headersRecebidos["forwarded"]).toBeUndefined();
      expect(headersRecebidos["x-forwarded-host"]).toBeUndefined();

      // F4: hop-by-hop nomeado em Connection removido nas duas direções.
      expect(headersRecebidos["x-cliente-hop"]).toBeUndefined();
      expect(res.headers.get("x-upstream-hop")).toBeNull();
      expect(res.headers.get("x-seguro")).toBe("manter");
    } finally {
      await closeServer(server);
    }
  });
});

describe("F2/S4 — Recuperação de CSRF, Sair seguro e sem loop em PublicOnlyShell", () => {
  it("Sair recupera CSRF via GET /api/auth/csrf quando falta em memória e conclui após 204", async () => {
    clearCsrfToken();
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ csrf_token: "csrf-recuperado-123" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    const user = userEvent.setup();
    render(<AccountHeader email="alice@example.com" />);

    await user.click(screen.getByRole("button", { name: /sair/i }));

    await vi.waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/entrar");
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const secondReq = fetchMock.mock.calls[1]?.[0] as Request;
    expect(secondReq.url).toContain("/api/auth/logout");
    expect(secondReq.headers.get("X-CSRF-Token")).toBe("csrf-recuperado-123");
    expect(getCsrfToken()).toBeNull();
  });

  it("Sair em erro 500 ou erro de rede NÃO conclui saída e informa que a sessão continua aberta", async () => {
    setCsrfToken("csrf-ativo-123");
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Internal Server Error" }), {
        status: 500,
        headers: { "content-type": "application/json" },
      }),
    );

    const user = userEvent.setup();
    render(<AccountHeader email="alice@example.com" />);

    await user.click(screen.getByRole("button", { name: /sair/i }));

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toMatch(/sessão.*aberta|não foi possível sair/i);
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("ChangePasswordForm em 403 recupera CSRF e exibe erro sem encerrar a sessão", async () => {
    setCsrfToken("csrf-antigo-403");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "CSRF token inválido" }), {
          status: 403,
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ csrf_token: "csrf-renovado-403" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );

    const user = userEvent.setup();
    render(<ChangePasswordForm />);

    await user.type(screen.getByLabelText(/senha atual/i), "senha-atual-12345");
    await user.type(screen.getByLabelText(/^nova senha$/i), "nova-senha-muito-segura-123");
    await user.type(screen.getByLabelText(/confirmar nova senha/i), "nova-senha-muito-segura-123");
    await user.click(screen.getByRole("button", { name: /alterar senha/i }));

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toMatch(/validar|tente novamente/i);
    expect(replaceMock).not.toHaveBeenCalled();
    expect(getCsrfToken()).toBe("csrf-renovado-403");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("PublicOnlyShell não redireciona em loop quando ?sessao_expirada=1 está presente", async () => {
    currentSearchParams = new URLSearchParams("sessao_expirada=1");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ id: "u1", email: "alice@example.com" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    render(
      <PublicOnlyShell>
        <div>Formulario</div>
      </PublicOnlyShell>,
    );

    await new Promise((r) => setTimeout(r, 30));
    expect(replaceMock).not.toHaveBeenCalled();
  });
});

describe("F5 — Guarda de OpenAPI no build (prebuild)", () => {
  it("package.json define prebuild conferindo OpenAPI e script falha quando openapi.json diverge", () => {
    const pkg = JSON.parse(readFileSync(path.join(webDir, "package.json"), "utf-8"));
    expect(pkg.scripts?.prebuild).toMatch(/check-openapi/);

    const tmpDir = mkdtempSync(path.join(os.tmpdir(), "training-web-check-openapi-"));
    try {
      const fakeOpenApi = path.join(tmpDir, "openapi.json");
      writeFileSync(fakeOpenApi, JSON.stringify({ openapi: "3.1.0", paths: {} }), "utf-8");

      let falhou = false;
      try {
        execFileSync(
          process.execPath,
          [path.join(webDir, "scripts", "check-openapi.mjs"), "--openapi", fakeOpenApi],
          { cwd: webDir, encoding: "utf-8", stdio: "pipe" },
        );
      } catch {
        falhou = true;
      }
      expect(falhou).toBe(true);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});

describe("Cabeçalhos de segurança em next.config.ts", () => {
  it("define CSP, X-Frame-Options, Referrer-Policy e X-Content-Type-Options e não usa rewrite fallback /api/*", async () => {
    expect(nextConfig.rewrites).toBeUndefined();
    expect(typeof nextConfig.headers).toBe("function");
    const rules = await nextConfig.headers!();
    const allHeaders = rules.flatMap((r) => r.headers);
    const byKey = new Map(allHeaders.map((h) => [h.key.toLowerCase(), h.value]));

    const csp = byKey.get("content-security-policy") ?? "";
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
    expect(csp).toContain("base-uri 'self'");
    expect(byKey.get("x-frame-options")).toBe("DENY");
    expect(byKey.get("referrer-policy")).toBe("strict-origin-when-cross-origin");
    expect(byKey.get("x-content-type-options")).toBe("nosniff");
  });
});
