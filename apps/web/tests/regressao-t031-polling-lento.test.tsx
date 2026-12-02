/**
 * T-031 (regressão R2-F4 da reavaliação OpenAI R2):
 * o polling de 3 s de DocumentsPanel não cancela nem sobrepõe uma consulta GET
 * válida que leve mais de 3 s para responder; o próximo poll só é agendado após
 * a conclusão do anterior, e o abort ocorre apenas ao desmontar/encerrar o ciclo.
 */

import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../src/api/schema";

type DocumentoPedido = components["schemas"]["DocumentoPedido"];
type ListaDocumentos = components["schemas"]["ListaDocumentos"];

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

function pedido(estado: DocumentoPedido["estado"]): DocumentoPedido {
  return {
    pedido_id: "66666666-6666-4666-8666-666666666666",
    nome_arquivo: "documento-lento.md",
    formato: "markdown",
    tamanho_bytes: 256,
    estado,
    motivo: null,
    document_version_id: estado === "pronto" ? "ver-lento" : null,
    criado_em: "2026-12-02T02:00:00Z",
    atualizado_em: "2026-12-02T02:00:05Z",
  };
}

function jsonResponse(body: ListaDocumentos): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

beforeEach(() => {
  pushMock.mockReset();
  replaceMock.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("Regressão T-031 (R2-F4) — Polling de documentos com resposta lenta (> 3 s)", () => {
  it("não cancela nem sobrepõe GET em voo que demora mais de 3 s e atualiza a lista quando conclui", async () => {
    vi.useFakeTimers();

    let getCount = 0;
    let pollSignal: AbortSignal | undefined;
    let resolveSlowPoll: ((res: Response) => void) | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      getCount += 1;
      if (getCount === 1) {
        return jsonResponse({ documentos: [pedido("pendente")] });
      }
      if (input instanceof Request) {
        pollSignal = input.signal;
      }
      return new Promise<Response>((resolve) => {
        resolveSlowPoll = resolve;
      });
    });

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    render(<DocumentsPanel />);

    // Carregamento inicial retorna pedido pendente
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(getCount).toBe(1);
    expect(screen.getByText(/pendente/i)).toBeInTheDocument();

    // Primeiro tick (3 s): inicia o poll lento
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(getCount).toBe(2);
    expect(pollSignal).toBeDefined();
    expect(pollSignal?.aborted).toBe(false);

    // Passam mais 6 s (atravessa dois intervalos de 3 s): NÃO aborta nem inicia GET sobreposto
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(getCount).toBe(2);
    expect(pollSignal?.aborted).toBe(false);

    // Resposta lenta chega após 9 s com estado pronto e atualiza a tela
    await act(async () => {
      resolveSlowPoll?.(jsonResponse({ documentos: [pedido("pronto")] }));
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText(/pronto/i)).toBeInTheDocument();

    // Sem pedidos ativos, nenhum novo GET é disparado
    await act(async () => {
      await vi.advanceTimersByTimeAsync(9000);
    });
    expect(getCount).toBe(2);
  });

  it("aborta a consulta lenta em voo (> 3 s) ao desmontar DocumentsPanel", async () => {
    vi.useFakeTimers();

    let getCount = 0;
    let pollSignal: AbortSignal | undefined;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      getCount += 1;
      if (getCount === 1) {
        return jsonResponse({ documentos: [pedido("processando")] });
      }
      if (input instanceof Request) {
        pollSignal = input.signal;
      }
      return new Promise<Response>(() => {});
    });

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    const { unmount } = render(<DocumentsPanel />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(getCount).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(getCount).toBe(2);
    expect(pollSignal?.aborted).toBe(false);

    // Atravessa mais 4 s sem abortar
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000);
    });
    expect(getCount).toBe(2);
    expect(pollSignal?.aborted).toBe(false);

    // Ao sair/desmontar a tela, aborta a consulta em voo
    unmount();
    expect(pollSignal?.aborted).toBe(true);
  });
});
