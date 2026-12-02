/**
 * T-031 (regressão revisão OpenAI):
 * - F2: AbortController no fetch do SSE (desmontagem e Nova conversa) e no polling de documentos.
 * - F3: primeiro evento `final` válido encerra o turno imediatamente sem aguardar EOF,
 *   ignora erro de transporte ou `final` posterior e suporta quadros SSE fragmentados.
 */

import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../src/api/schema";

type ChatResponse = components["schemas"]["ChatResponse"];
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
  usePathname: () => "/chat",
}));

function sampleOkResponse(front = "Frente sem EOF"): ChatResponse {
  return {
    status: "ok",
    mensagem: "Concluído imediatamente.",
    itens: [
      {
        item_id: "item-f3-1",
        conteudo: {
          tipo: "flashcard",
          front,
          back: "Verso do cartão.",
          bloom_level: "compreender",
          citations: [{ chunk_ref: "C1", evidence: "Evidência literal." }],
        },
      },
    ],
    omissoes: [],
    fontes: [],
    motivo_recusa: null,
    chat_turn_id: "turn-f3",
    trace_id: "trace-f3",
  };
}

beforeEach(async () => {
  pushMock.mockReset();
  replaceMock.mockReset();
  const csrf = await import("../src/api/csrf");
  csrf.setCsrfToken("csrf-sse-abort-test");
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("Regressão T-031 (F2) — AbortController no SSE e no polling", () => {
  it("aborta fetch e cancela leitor SSE ao desmontar ChatPanel durante stream aberto", async () => {
    let capturedSignal: AbortSignal | undefined;
    let streamCancelled = false;

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          new TextEncoder().encode(
            'event: progress\ndata: {"stage":"E1","label":"entendendo","sequence":1,"seconds":0.01}\n\n',
          ),
        );
      },
      cancel() {
        streamCancelled = true;
      },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      capturedSignal = init?.signal ?? undefined;
      return new Response(stream, {
        status: 200,
        headers: { "content-type": "text/event-stream; charset=utf-8" },
      });
    });

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    const { unmount } = render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Stream aberto");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    expect(await screen.findByText(/entendendo/i)).toBeInTheDocument();
    expect(capturedSignal).toBeDefined();
    expect(capturedSignal?.aborted).toBe(false);

    unmount();

    expect(capturedSignal?.aborted).toBe(true);
    await waitFor(() => {
      expect(streamCancelled).toBe(true);
    });
  });

  it("aborta stream ativo ao clicar em Nova conversa e limpa o estado sem alerta de erro", async () => {
    let capturedSignal: AbortSignal | undefined;
    let streamCancelled = false;

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          new TextEncoder().encode(
            'event: progress\ndata: {"stage":"E1","label":"entendendo","sequence":1,"seconds":0.01}\n\n',
          ),
        );
      },
      cancel() {
        streamCancelled = true;
      },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      capturedSignal = init?.signal ?? undefined;
      return new Response(stream, {
        status: 200,
        headers: { "content-type": "text/event-stream; charset=utf-8" },
      });
    });

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Turno interrompido pelo usuário");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    expect(await screen.findByText(/entendendo/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /nova conversa/i }));

    expect(capturedSignal?.aborted).toBe(true);
    await waitFor(() => {
      expect(streamCancelled).toBe(true);
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText(/entendendo/i)).not.toBeInTheDocument();
  });

  it("aborta polling em voo de DocumentsPanel ao desmontar", async () => {
    vi.useFakeTimers();
    const signals: AbortSignal[] = [];

    const pendente: ListaDocumentos = {
      documentos: [
        {
          pedido_id: "55555555-5555-4555-8555-555555555555",
          nome_arquivo: "ativo.md",
          formato: "markdown",
          tamanho_bytes: 100,
          estado: "pendente",
          motivo: null,
          document_version_id: null,
          criado_em: "2026-12-02T01:00:00Z",
          atualizado_em: "2026-12-02T01:00:00Z",
        },
      ],
    };

    let callCount = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      callCount += 1;
      if (input instanceof Request && input.signal) {
        signals.push(input.signal);
      }
      if (callCount === 1) {
        return new Response(JSON.stringify(pendente), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      // 2ª chamada (polling) permanece pendente até ser abortada no unmount
      return new Promise<Response>(() => {});
    });

    const { DocumentsPanel } = await import("../src/components/documents/DocumentsPanel");
    const { unmount } = render(<DocumentsPanel />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(callCount).toBe(2);
    expect(signals.length).toBeGreaterThanOrEqual(2);
    const pollSignal = signals[signals.length - 1]!;
    expect(pollSignal.aborted).toBe(false);

    unmount();
    expect(pollSignal.aborted).toBe(true);
  });
});

describe("Regressão T-031 (F3) — Evento final imediato sem EOF e resistência a erro posterior", () => {
  it("substitui progresso pelo resultado final assim que event: final chega, mesmo sem fechar o stream", async () => {
    const encoder = new TextEncoder();
    let streamController: ReadableStreamDefaultController<Uint8Array> | null = null;
    let streamCancelled = false;

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        streamController = controller;
      },
      cancel() {
        streamCancelled = true;
      },
    });

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(stream, {
        status: 200,
        headers: { "content-type": "text/event-stream; charset=utf-8" },
      }),
    );

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Sem EOF");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    await waitFor(() => {
      expect(streamController).not.toBeNull();
    });

    streamController!.enqueue(
      encoder.encode(
        `event: final\ndata: ${JSON.stringify(sampleOkResponse("Cartão imediato sem EOF"))}\n\n`,
      ),
    );
    // Propositalmente NÃO chama streamController.close()

    expect(await screen.findByText("Cartão imediato sem EOF")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: /progresso/i })).not.toBeInTheDocument();
    await waitFor(() => {
      expect(streamCancelled).toBe(true);
    });
  });

  it("preserva o primeiro evento final válido mesmo com segundo final ou erro posterior e suporta chunks fragmentados", async () => {
    const { readChatSseStream } = await import("../src/api/sse");
    const encoder = new TextEncoder();
    const first = sampleOkResponse("Primeiro final válido");
    const second = sampleOkResponse("Segundo final indevido");

    const fullPayload = [
      'event: progress\r\ndata: {"stage":"E1","label":"entendendo","sequence":1,"seconds":0.02}\r\n\r\n',
      `event: final\r\ndata: ${JSON.stringify(first)}\r\n\r\n`,
      `event: final\r\ndata: ${JSON.stringify(second)}\r\n\r\n`,
    ].join("");

    const bytes = encoder.encode(fullPayload);
    let offset = 0;
    const stream = new ReadableStream<Uint8Array>({
      pull(controller) {
        // Fragmenta em fatias pequenas (inclusive no meio de CRLF e JSON UTF-8)
        if (offset < bytes.length) {
          controller.enqueue(bytes.slice(offset, offset + 17));
          offset += 17;
          return;
        }
        controller.error(new Error("Erro de transporte após o final"));
      },
    });

    const progressLabels: string[] = [];
    const result = await readChatSseStream(
      new Response(stream, {
        status: 200,
        headers: { "content-type": "text/event-stream; charset=utf-8" },
      }),
      (ev) => progressLabels.push(ev.label),
    );

    expect(progressLabels).toEqual(["entendendo"]);
    expect(result.finalResponse.itens?.[0]?.conteudo.tipo).toBe("flashcard");
    if (result.finalResponse.itens?.[0]?.conteudo.tipo === "flashcard") {
      expect(result.finalResponse.itens[0].conteudo.front).toBe("Primeiro final válido");
    }
  });
});
