/**
 * T-031 (regressão seguranca-llm): recuperação automática de CSRF via ensureCsrfToken()
 * após recarregamento da aba (F5) em DocumentsPanel e ChatPanel, e distinção 401 vs 403.
 */

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../src/api/schema";

type DocumentoPedido = components["schemas"]["DocumentoPedido"];
type ListaDocumentos = components["schemas"]["ListaDocumentos"];
type ChatResponse = components["schemas"]["ChatResponse"];

const pushMock = vi.fn();
const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
    replace: replaceMock,
    refresh: vi.fn(),
  }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/chat",
}));

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function requestUrl(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.toString();
  return input.url;
}

function requestMethod(input: RequestInfo | URL, init?: RequestInit): string {
  if (init?.method) return init.method.toUpperCase();
  if (typeof Request !== "undefined" && input instanceof Request) {
    return input.method.toUpperCase();
  }
  return "GET";
}

function requestHeader(
  input: RequestInfo | URL,
  init: RequestInit | undefined,
  name: string,
): string | null {
  if (init?.headers) {
    const h = new Headers(init.headers);
    const val = h.get(name);
    if (val !== null) return val;
  }
  if (typeof Request !== "undefined" && input instanceof Request) {
    return input.headers.get(name);
  }
  return null;
}

beforeEach(async () => {
  pushMock.mockReset();
  replaceMock.mockReset();
  const csrf = await import("../src/api/csrf");
  csrf.clearCsrfToken();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Regressão T-031 — Recuperação de CSRF após F5 e tratamento de 403 vs 401", () => {
  it("DocumentsPanel recupera CSRF via GET /api/auth/csrf antes de POST /api/documents quando memória está vazia", async () => {
    const pedido: DocumentoPedido = {
      pedido_id: "44444444-4444-4444-8444-444444444444",
      nome_arquivo: "pos-f5.md",
      formato: "markdown",
      tamanho_bytes: 24,
      estado: "pendente",
      motivo: null,
      document_version_id: null,
      criado_em: "2026-12-02T01:00:00Z",
      atualizado_em: "2026-12-02T01:00:00Z",
    };

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = requestUrl(input);
      const method = requestMethod(input, init);
      if (method === "GET" && url.includes("/api/documents")) {
        return jsonResponse({ documentos: [] } satisfies ListaDocumentos);
      }
      if (method === "GET" && url.includes("/api/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-recuperado-doc" });
      }
      if (method === "POST" && url.includes("/api/documents")) {
        return jsonResponse(pedido, 202);
      }
      throw new Error(`Chamada inesperada: ${method} ${url}`);
    });

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    const user = userEvent.setup();
    render(<DocumentsPanel />);

    const input = await screen.findByLabelText(/selecionar documento/i);
    const file = new File(["# Conteúdo após F5"], "pos-f5.md", { type: "text/markdown" });
    await user.upload(input, file);
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    expect(await screen.findByText("pos-f5.md")).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find(
      ([req, init]) => requestMethod(req, init) === "POST" && requestUrl(req).includes("/api/documents"),
    );
    expect(postCall).toBeDefined();
    expect(requestHeader(postCall![0], postCall![1], "X-CSRF-Token")).toBe("csrf-recuperado-doc");
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("ChatPanel recupera CSRF via GET /api/auth/csrf antes de POST /api/chat quando memória está vazia", async () => {
    const resposta: ChatResponse = {
      status: "recusa",
      mensagem: "Sem documentos prontos.",
      itens: [],
      omissoes: [],
      fontes: [],
      motivo_recusa: null,
      chat_turn_id: "turn-f5",
      trace_id: "trace-f5",
    };
    const sse = `event: final\ndata: ${JSON.stringify(resposta)}\n\n`;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = requestUrl(input);
      const method = requestMethod(input, init);
      if (method === "GET" && url.includes("/api/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-recuperado-chat" });
      }
      if (method === "POST" && url.includes("/api/chat")) {
        return new Response(sse, {
          status: 200,
          headers: { "content-type": "text/event-stream; charset=utf-8" },
        });
      }
      throw new Error(`Chamada inesperada: ${method} ${url}`);
    });

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Mensagem após F5");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    expect(await screen.findByText("Sem documentos prontos.")).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find(
      ([req, init]) => requestMethod(req, init) === "POST" && requestUrl(req).includes("/api/chat"),
    );
    expect(postCall).toBeDefined();
    expect(requestHeader(postCall![0], postCall![1], "X-CSRF-Token")).toBe("csrf-recuperado-chat");
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("403 persistente em POST /api/chat não redireciona para /entrar?sessao_expirada=1 e mantém opção Reenviar", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-stale");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = requestUrl(input);
      const method = requestMethod(input, init);
      if (method === "GET" && url.includes("/api/auth/csrf")) {
        return jsonResponse({ csrf_token: "csrf-novo" });
      }
      if (method === "POST" && url.includes("/api/chat")) {
        return jsonResponse({ detail: "CSRF inválido" }, 403);
      }
      throw new Error(`Chamada inesperada: ${method} ${url}`);
    });

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Mensagem que não pode sumir");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /reenviar/i })).toBeInTheDocument();
    expect(screen.getByText("Mensagem que não pode sumir")).toBeInTheDocument();
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("401 em POST /api/chat limpa CSRF e redireciona para /entrar?sessao_expirada=1", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-valido");

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonResponse({ detail: "Unauthorized" }, 401));

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Sessão expirada");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/entrar?sessao_expirada=1");
    });
    expect(csrf.getCsrfToken()).toBeNull();
  });

  it("não emite POST /api/chat nem POST /api/documents quando GET /api/auth/csrf falha (503)", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = requestUrl(input);
      const method = requestMethod(input, init);
      if (method === "GET" && url.includes("/api/documents")) {
        return jsonResponse({ documentos: [] } satisfies ListaDocumentos);
      }
      if (method === "GET" && url.includes("/api/auth/csrf")) {
        return jsonResponse({ detail: "Serviço indisponível" }, 503);
      }
      throw new Error(`POST não deveria ser emitido sem token CSRF: ${method} ${url}`);
    });

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Sem CSRF disponível");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /reenviar/i })).toBeInTheDocument();
    expect(replaceMock).not.toHaveBeenCalled();

    const postCalls = fetchMock.mock.calls.filter(
      ([req, init]) => requestMethod(req, init) === "POST",
    );
    expect(postCalls).toHaveLength(0);
  });
});
