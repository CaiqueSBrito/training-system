/**
 * T-031 (G3): testes de componente do chat de estudo, itens, fontes e texto puro
 * (WEB-CHT-001, WEB-ITM-001, WEB-TXT-001; ADR-0011, ADR-0018).
 *
 * Dublê restrito à fronteira de rede (fetch/ReadableStream) para validar leitura
 * SSE incremental, ordem dos rótulos de progresso, flashcards, questões com
 * correção e explicação, fontes via GET /api/lineage/items/{id}, recusa/insuficiente/erro,
 * reenvio após conexão interrompida e renderização literal de payloads XSS.
 */

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { components } from "../src/api/schema";

type ChatResponse = components["schemas"]["ChatResponse"];
type DeliveredItem = components["schemas"]["DeliveredItem"];
type ItemLineage = components["schemas"]["ItemLineage"];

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

function sseResponse(frames: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const frame of frames) {
        controller.enqueue(encoder.encode(frame));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: {
      "content-type": "text/event-stream; charset=utf-8",
      "cache-control": "no-cache",
    },
  });
}

function progressFrame(stage: string, label: string, sequence: number, seconds = 0.05): string {
  return `event: progress\ndata: ${JSON.stringify({ stage, label, sequence, seconds })}\n\n`;
}

function finalFrame(payload: ChatResponse): string {
  return `event: final\ndata: ${JSON.stringify(payload)}\n\n`;
}

function flashcardItem(overrides: Partial<DeliveredItem> = {}): DeliveredItem {
  return {
    item_id: "item-fc-1",
    conteudo: {
      tipo: "flashcard",
      front: "Qual é a função principal da membrana celular?",
      back: "Controlar a entrada e a saída de substâncias por permeabilidade seletiva.",
      bloom_level: "compreender",
      citations: [
        {
          chunk_ref: "C1",
          evidence: "Ela regula a entrada e a saída de substâncias.",
        },
      ],
    },
    ...overrides,
  };
}

function questionItem(overrides: Partial<DeliveredItem> = {}): DeliveredItem {
  return {
    item_id: "item-q-1",
    conteudo: {
      tipo: "question",
      stem: "Qual estrutura forma a base da membrana celular?",
      options: [
        "Parede de celulose rígida",
        "Bicamada de fosfolipídios",
        "Rede exclusiva de ácidos nucleicos",
      ],
      correct_index: 1,
      explanation: "A estrutura básica da membrana é uma bicamada de fosfolipídios.",
      bloom_level: "lembrar",
      citations: [
        {
          chunk_ref: "C2",
          evidence: "A estrutura básica da membrana é uma bicamada de fosfolipídios.",
        },
      ],
    },
    ...overrides,
  };
}

function sampleLineage(itemId: string, item: DeliveredItem): { lineage: ItemLineage; spans: Record<string, unknown[]> } {
  return {
    lineage: {
      item_id: itemId,
      chat_turn_id: "turn-001",
      trace_id: "trace-001",
      content: item.conteudo,
      citations: [
        {
          citation_id: "cit-1",
          chunk_ref: "C1",
          chunk_id: "chunk-1",
          document_id: "doc-biologia-01",
          document_version_id: "ver-biologia-01",
          page: 4,
          section_path: ["Biologia", "Membrana celular"],
          evidence: "Ela regula a entrada e a saída de substâncias.",
        },
      ],
    },
    spans: { "cit-1": [] },
  };
}

beforeEach(() => {
  pushMock.mockReset();
  replaceMock.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("WEB-CHT-001 — Chat com progresso SSE via fetch (ChatPanel)", () => {
  it("envia POST /api/chat com fetch, X-CSRF-Token e session_id, exibe rótulos de progresso em ordem e substitui pelo resultado final", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-chat-123");

    const encoder = new TextEncoder();
    const controllers: ReadableStreamDefaultController<Uint8Array>[] = [];
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controllers.push(controller);
      },
    });

    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(stream, {
        status: 200,
        headers: { "content-type": "text/event-stream; charset=utf-8" },
      }),
    );

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Gere um flashcard sobre membrana celular");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    const [reqInput, reqInit] = fetchMock.mock.calls[0]!;
    const reqUrl = typeof reqInput === "string" ? reqInput : reqInput instanceof URL ? reqInput.toString() : reqInput.url;
    expect(reqUrl).toContain("/api/chat");
    const headers = new Headers(reqInit?.headers);
    expect(headers.get("X-CSRF-Token")).toBe("csrf-chat-123");
    const sentBody = JSON.parse(String(reqInit?.body));
    expect(sentBody.mensagem).toBe("Gere um flashcard sobre membrana celular");
    expect(typeof sentBody.session_id).toBe("string");
    expect(sentBody.session_id.length).toBeGreaterThan(0);

    // Envia progresso incremental em ordem (com keepalive no meio)
    const ctrl = controllers[0]!;
    ctrl.enqueue(encoder.encode(": keepalive\n\n"));
    ctrl.enqueue(encoder.encode(progressFrame("E1", "entendendo", 1)));
    expect(await screen.findByText(/entendendo/i)).toBeInTheDocument();

    ctrl.enqueue(encoder.encode(progressFrame("E5", "buscando", 2)));
    expect(await screen.findByText(/buscando/i)).toBeInTheDocument();

    ctrl.enqueue(encoder.encode(progressFrame("E8", "gerando", 3)));
    expect(await screen.findByText(/gerando/i)).toBeInTheDocument();

    ctrl.enqueue(encoder.encode(progressFrame("E10", "verificando", 4)));
    expect(await screen.findByText(/verificando/i)).toBeInTheDocument();

    const item = flashcardItem();
    const resposta: ChatResponse = {
      status: "ok",
      mensagem: "Aqui está seu flashcard.",
      itens: [item],
      omissoes: [],
      fontes: [],
      motivo_recusa: null,
      chat_turn_id: "turn-001",
      trace_id: "trace-001",
    };
    ctrl.enqueue(encoder.encode(finalFrame(resposta)));
    ctrl.close();

    // Resultado final substitui o progresso
    expect(await screen.findByText("Qual é a função principal da membrana celular?")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: /progresso/i })).not.toBeInTheDocument();
    csrf.clearCsrfToken();
  });

  it.each([
    ["recusa", "Mensagem excede o limite permitido."],
    ["conteudo_insuficiente", "Os documentos enviados não cobrem esse tema com evidência suficiente."],
    ["fora_de_escopo", "Esse pedido está fora do escopo dos seus documentos."],
    ["erro", "Não foi possível concluir o turno."],
  ] as const)(
    "exibe a mensagem da API e nenhum item quando o evento final tem status %s",
    async (status, mensagem) => {
      const csrf = await import("../src/api/csrf");
      csrf.setCsrfToken("csrf-chat-teste");
      const resposta: ChatResponse = {
        status,
        mensagem,
        itens: [],
        omissoes: [],
        fontes: [],
        motivo_recusa: status === "recusa" ? "tamanho_excedido" : null,
        chat_turn_id: "turn-recusa",
        trace_id: "trace-recusa",
      };

      vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
        sseResponse([progressFrame("E1", "entendendo", 1), finalFrame(resposta)]),
      );

      const { ChatPanel } = await import("../src/components/chat/ChatPanel");
      const user = userEvent.setup();
      render(<ChatPanel />);

      await user.type(screen.getByLabelText(/mensagem/i), "Pedido de teste");
      await user.click(screen.getByRole("button", { name: /enviar/i }));

      expect(await screen.findByText(mensagem)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /virar cartão/i })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /ver fontes/i })).not.toBeInTheDocument();
      csrf.clearCsrfToken();
    },
  );

  it("informa falha e permite reenviar quando a conexão é interrompida antes do evento final", async () => {
    const csrf = await import("../src/api/csrf");
    csrf.setCsrfToken("csrf-chat-teste");
    const item = flashcardItem();
    const respostaOk: ChatResponse = {
      status: "ok",
      mensagem: "Concluído após reenvio.",
      itens: [item],
      omissoes: [],
      fontes: [],
      motivo_recusa: null,
      chat_turn_id: "turn-retry",
      trace_id: "trace-retry",
    };

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      // 1ª tentativa: stream encerra após progress sem enviar event: final
      .mockResolvedValueOnce(sseResponse([progressFrame("E1", "entendendo", 1)]))
      // 2ª tentativa (Reenviar): conclui normalmente
      .mockResolvedValueOnce(
        sseResponse([progressFrame("E1", "entendendo", 1), finalFrame(respostaOk)]),
      );

    const { ChatPanel } = await import("../src/components/chat/ChatPanel");
    const user = userEvent.setup();
    render(<ChatPanel />);

    await user.type(screen.getByLabelText(/mensagem/i), "Gere um flashcard");
    await user.click(screen.getByRole("button", { name: /enviar/i }));

    const alerta = await screen.findByRole("alert");
    expect(alerta.textContent).toMatch(/conexão|interrompida|falha/i);

    const botaoReenviar = screen.getByRole("button", { name: /reenviar/i });
    await user.click(botaoReenviar);

    expect(await screen.findByText("Qual é a função principal da membrana celular?")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("WEB-ITM-001 — Flashcards, questionários e fontes", () => {
  it("vira o flashcard para exibir o verso e alterna de volta para a frente", async () => {
    const { FlashcardCard } = await import("../src/components/chat/FlashcardCard");
    const item = flashcardItem();
    const user = userEvent.setup();

    render(<FlashcardCard item={item} />);

    expect(screen.getByText("Qual é a função principal da membrana celular?")).toBeInTheDocument();
    expect(
      screen.queryByText("Controlar a entrada e a saída de substâncias por permeabilidade seletiva."),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /virar cartão/i }));
    expect(
      screen.getByText("Controlar a entrada e a saída de substâncias por permeabilidade seletiva."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /mostrar frente/i }));
    expect(
      screen.queryByText("Controlar a entrada e a saída de substâncias por permeabilidade seletiva."),
    ).not.toBeInTheDocument();
  });

  it("corrige questão após escolha de alternativa, indicando acerto/erro, a correta e a explicação", async () => {
    const { QuestionCard } = await import("../src/components/chat/QuestionCard");
    const item = questionItem();
    const user = userEvent.setup();

    render(<QuestionCard item={item} />);

    expect(screen.getByText("Qual estrutura forma a base da membrana celular?")).toBeInTheDocument();
    expect(
      screen.queryByText("A estrutura básica da membrana é uma bicamada de fosfolipídios."),
    ).not.toBeInTheDocument();

    // Escolhe alternativa incorreta (índice 0)
    await user.click(screen.getByRole("button", { name: /parede de celulose rígida/i }));

    expect(screen.getByText(/incorret|errou/i)).toBeInTheDocument();
    expect(screen.getByText(/resposta correta|correta/i)).toBeInTheDocument();
    expect(
      screen.getByText("A estrutura básica da membrana é uma bicamada de fosfolipídios."),
    ).toBeInTheDocument();
  });

  it("consulta GET /api/lineage/items/{id} ao abrir fontes e exibe documento, página, seção e trecho citado", async () => {
    const item = flashcardItem();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(sampleLineage(item.item_id, item)), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const { FlashcardCard } = await import("../src/components/chat/FlashcardCard");
    const user = userEvent.setup();
    render(<FlashcardCard item={item} />);

    await user.click(screen.getByRole("button", { name: /ver fontes/i }));

    expect(await screen.findByText(/Ela regula a entrada e a saída de substâncias\./)).toBeInTheDocument();
    expect(screen.getByText(/doc-biologia-01/)).toBeInTheDocument();
    expect(screen.getByText(/página 4/i)).toBeInTheDocument();
    expect(screen.getByText(/Biologia.*Membrana celular/)).toBeInTheDocument();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const req = fetchMock.mock.calls[0]?.[0];
    expect(req).toBeDefined();
    const url = typeof req === "string" ? req : req instanceof URL ? req.toString() : req!.url;
    expect(url).toContain(`/api/lineage/items/${item.item_id}`);
  });
});

describe("WEB-TXT-001 — Conteúdo gerado e fontes somente como texto (ADR-0018)", () => {
  it("renderiza verso de flashcard e fonte contendo <img src=x onerror=alert(1)> literalmente sem criar img", async () => {
    const payloadXss = "<img src=x onerror=alert(1)>";
    const itemXss = flashcardItem({
      item_id: "item-xss-1",
      conteudo: {
        tipo: "flashcard",
        front: `Pergunta segura ${payloadXss}`,
        back: `Verso literal ${payloadXss}`,
        bloom_level: "lembrar",
        citations: [{ chunk_ref: "C1", evidence: `Trecho ${payloadXss}` }],
      },
    });

    const lineageXss = sampleLineage("item-xss-1", itemXss);
    lineageXss.lineage.citations[0]!.evidence = `Trecho ${payloadXss}`;
    lineageXss.lineage.citations[0]!.section_path = [`Seção ${payloadXss}`];

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(lineageXss), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const { FlashcardCard } = await import("../src/components/chat/FlashcardCard");
    const user = userEvent.setup();
    const { container } = render(<FlashcardCard item={itemXss} />);

    expect(screen.getByText(`Pergunta segura ${payloadXss}`)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /virar cartão/i }));
    expect(screen.getByText(`Verso literal ${payloadXss}`)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /ver fontes/i }));
    expect(await screen.findByText(`Trecho ${payloadXss}`)).toBeInTheDocument();

    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });
});
