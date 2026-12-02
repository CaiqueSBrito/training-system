/**
 * T-031 (G3): testes de componente da tela de documentos (WEB-DOC-001, WEB-TXT-001).
 *
 * Dublê restrito à fronteira de rede (fetch) para validar validação no cliente
 * (20 MiB e extensões pdf/docx/md), envio bruto com X-File-Name e X-CSRF-Token,
 * polling a cada 3 s enquanto houver pedido ativo, motivos em linguagem simples
 * e renderização literal sem HTML/XSS.
 */

import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../src/api/schema";

type DocumentoPedido = components["schemas"]["DocumentoPedido"];
type ListaDocumentos = components["schemas"]["ListaDocumentos"];
type RecusaEnvio = components["schemas"]["RecusaEnvio"];

const pushMock = vi.fn();
const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
    replace: replaceMock,
    refresh: vi.fn(),
  }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/documentos",
}));

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function pedidoBase(overrides: Partial<DocumentoPedido> = {}): DocumentoPedido {
  return {
    pedido_id: "11111111-1111-4111-8111-111111111111",
    nome_arquivo: "membrana-celular.md",
    formato: "markdown",
    tamanho_bytes: 512,
    estado: "pendente",
    motivo: null,
    document_version_id: null,
    criado_em: "2026-12-01T18:00:00Z",
    atualizado_em: "2026-12-01T18:00:00Z",
    ...overrides,
  };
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

function requestHeader(input: RequestInfo | URL, init: RequestInit | undefined, name: string): string | null {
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

beforeEach(() => {
  pushMock.mockReset();
  replaceMock.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("WEB-DOC-001 — Envio e estado dos documentos (DocumentsPanel)", () => {
  it("recusa no cliente arquivo acima de 20 MiB sem chamar POST /api/documents", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ documentos: [] } satisfies ListaDocumentos),
    );

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    render(<DocumentsPanel />);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    const input = screen.getByLabelText(/selecionar documento|arquivo/i) as HTMLInputElement;
    const arquivoGrande = new File(["x"], "apostila-grande.pdf", { type: "application/pdf" });
    Object.defineProperty(arquivoGrande, "size", { value: 25 * 1024 * 1024 });

    fireEvent.change(input, { target: { files: [arquivoGrande] } });

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toMatch(/20\s*MiB/i);

    const chamadasPost = fetchMock.mock.calls.filter(
      ([req, init]) => requestMethod(req, init) === "POST",
    );
    expect(chamadasPost).toHaveLength(0);
  });

  it("recusa no cliente extensão não aceita (.txt/.exe) sem chamar POST /api/documents", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ documentos: [] } satisfies ListaDocumentos),
    );

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    render(<DocumentsPanel />);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    const input = screen.getByLabelText(/selecionar documento|arquivo/i) as HTMLInputElement;
    const arquivoInvalido = new File(["texto simples"], "notas.txt", { type: "text/plain" });

    fireEvent.change(input, { target: { files: [arquivoInvalido] } });

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toMatch(/pdf|docx|markdown|formato|extensão/i);

    const chamadasPost = fetchMock.mock.calls.filter(
      ([req, init]) => requestMethod(req, init) === "POST",
    );
    expect(chamadasPost).toHaveLength(0);
  });

  it("envia Markdown válido com X-File-Name e X-CSRF-Token, mostra pendente, faz polling a cada 3 s e para quando pronto", async () => {
    vi.useFakeTimers();

    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-doc-upload-123");

    const pendente = pedidoBase({
      nome_arquivo: "biologia celular.md",
      estado: "pendente",
    });
    const processando = pedidoBase({
      nome_arquivo: "biologia celular.md",
      estado: "processando",
    });
    const pronto = pedidoBase({
      nome_arquivo: "biologia celular.md",
      estado: "pronto",
      document_version_id: "ver-001",
    });

    let getCount = 0;
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const method = requestMethod(input, init);
      const url = requestUrl(input);
      if (method === "GET" && url.includes("/api/documents")) {
        getCount += 1;
        if (getCount === 1) {
          return jsonResponse({ documentos: [] } satisfies ListaDocumentos);
        }
        if (getCount === 2) {
          return jsonResponse({ documentos: [processando] } satisfies ListaDocumentos);
        }
        return jsonResponse({ documentos: [pronto] } satisfies ListaDocumentos);
      }
      if (method === "POST" && url.includes("/api/documents")) {
        return jsonResponse(pendente, 202);
      }
      throw new Error(`Requisição inesperada: ${method} ${url}`);
    });

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    render(<DocumentsPanel />);

    // Carregamento inicial GET /api/documents
    await act(async () => {
      await Promise.resolve();
    });
    expect(getCount).toBe(1);

    const input = screen.getByLabelText(/selecionar documento|arquivo/i) as HTMLInputElement;
    const arquivoMd = new File(["# Biologia\n\nA membrana celular regula o transporte."], "biologia celular.md", {
      type: "text/markdown",
    });
    fireEvent.change(input, { target: { files: [arquivoMd] } });

    const botaoEnviar = screen.getByRole("button", { name: /enviar/i });
    await act(async () => {
      fireEvent.click(botaoEnviar);
      await Promise.resolve();
    });

    // Verifica cabeçalhos do POST /api/documents (corpo bruto + X-File-Name + X-CSRF-Token)
    const postCall = fetchMock.mock.calls.find(([req, init]) => requestMethod(req, init) === "POST");
    expect(postCall).toBeDefined();
    expect(requestHeader(postCall![0], postCall![1], "X-CSRF-Token")).toBe("csrf-doc-upload-123");
    expect(requestHeader(postCall![0], postCall![1], "X-File-Name")).toBe(
      encodeURIComponent("biologia celular.md"),
    );

    // Aparece imediatamente como pendente
    expect(screen.getByText("biologia celular.md")).toBeInTheDocument();
    expect(screen.getByText(/pendente/i)).toBeInTheDocument();

    // Após 3 s: polling atualiza para processando
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(getCount).toBe(2);
    expect(screen.getByText(/processando/i)).toBeInTheDocument();

    // Após mais 3 s: polling atualiza para pronto
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(getCount).toBe(3);
    expect(screen.getByText(/pronto/i)).toBeInTheDocument();

    // Sem pedidos ativos, o polling deve parar (avançar 9 s não dispara novos GETs)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(9000);
    });
    expect(getCount).toBe(3);

    csrf.clearCsrfToken();
  });

  it("exibe motivos de pedido recusado e falhou em linguagem simples (sem código técnico cru)", async () => {
    const lista: ListaDocumentos = {
      documentos: [
        pedidoBase({
          pedido_id: "22222222-2222-4222-8222-222222222222",
          nome_arquivo: "suspeito.md",
          estado: "recusado",
          motivo: "injecao_detectada",
        }),
        pedidoBase({
          pedido_id: "33333333-3333-4333-8333-333333333333",
          nome_arquivo: "corrompido.docx",
          formato: "docx",
          estado: "falhou",
          motivo: "indisponibilidade_temporaria",
        }),
      ],
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonResponse(lista));

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    render(<DocumentsPanel />);

    expect(await screen.findByText("suspeito.md")).toBeInTheDocument();
    expect(screen.getByText("corrompido.docx")).toBeInTheDocument();

    const bodyText = document.body.textContent ?? "";
    expect(bodyText).not.toContain("injecao_detectada");
    expect(bodyText).not.toContain("indisponibilidade_temporaria");
    expect(bodyText).toMatch(/recusado|segur|instruções/i);
    expect(bodyText).toMatch(/temporária|novamente/i);
  });

  it("exibe recusa síncrona da API (429 ingestoes_simultaneas) em linguagem simples", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-doc-429");

    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ documentos: [] } satisfies ListaDocumentos))
      .mockResolvedValueOnce(
        jsonResponse({ motivo: "ingestoes_simultaneas" } satisfies RecusaEnvio, 429),
      );

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    const user = userEvent.setup();
    render(<DocumentsPanel />);

    await screen.findByLabelText(/selecionar documento|arquivo/i);
    const input = screen.getByLabelText(/selecionar documento|arquivo/i) as HTMLInputElement;
    const arquivoMd = new File(["# Teste\n\nConteúdo válido."], "teste.md", {
      type: "text/markdown",
    });

    await user.upload(input, arquivoMd);
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).not.toContain("ingestoes_simultaneas");
    expect(alerta.textContent).toMatch(/processamento|aguarde/i);
    csrf.clearCsrfToken();
  });
});

describe("WEB-TXT-001 — Nome de arquivo vindo da API renderizado somente como texto", () => {
  it("renderiza nome de arquivo com <img src=x onerror=alert(1)> literalmente sem criar elemento img", async () => {
    const payloadXss = "<img src=x onerror=alert(1)>.md";
    const lista: ListaDocumentos = {
      documentos: [
        pedidoBase({
          nome_arquivo: payloadXss,
          estado: "pronto",
          document_version_id: "ver-xss",
        }),
      ],
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonResponse(lista));

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    const { container } = render(<DocumentsPanel />);

    expect(await screen.findByText(payloadXss)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });
});
