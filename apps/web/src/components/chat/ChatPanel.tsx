"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { clearCsrfToken, getCsrfToken } from "@/api/csrf";
import type { components } from "@/api/schema";
import { readChatSseStream } from "@/api/sse";
import { FlashcardCard } from "./FlashcardCard";
import { QuestionCard } from "./QuestionCard";

type ChatRequest = components["schemas"]["ChatRequest"];
type ChatResponse = components["schemas"]["ChatResponse"];

interface ChatTurnState {
  id: string;
  userMessage: string;
  status: "streaming" | "done" | "error";
  progressLabels: string[];
  response?: ChatResponse;
  errorMessage?: string;
}

function createId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `sess-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

export function ChatPanel() {
  const router = useRouter();
  const [sessionId, setSessionId] = useState<string>(() => createId());
  const [messageInput, setMessageInput] = useState("");
  const [turns, setTurns] = useState<ChatTurnState[]>([]);
  const [busy, setBusy] = useState(false);

  async function sendMessage(text: string, retryTurnId?: string) {
    const trimmed = text.trim();
    if (!trimmed) {
      return;
    }

    const turnId = retryTurnId ?? createId();
    setBusy(true);

    setTurns((prev) => {
      if (retryTurnId) {
        return prev.map((t) =>
          t.id === retryTurnId
            ? {
                ...t,
                status: "streaming",
                progressLabels: [],
                response: undefined,
                errorMessage: undefined,
              }
            : t,
        );
      }
      return [
        ...prev,
        {
          id: turnId,
          userMessage: trimmed,
          status: "streaming",
          progressLabels: [],
        },
      ];
    });

    try {
      const headers = new Headers();
      headers.set("Content-Type", "application/json");
      headers.set("Accept", "text/event-stream");
      const csrf = getCsrfToken();
      if (csrf) {
        headers.set("X-CSRF-Token", csrf);
      }

      const body: ChatRequest = {
        session_id: sessionId,
        mensagem: trimmed,
      };

      const response = await fetch("/api/chat", {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify(body),
      });

      if (response.status === 401 || response.status === 403) {
        clearCsrfToken();
        router.replace("/entrar?sessao_expirada=1");
        return;
      }

      if (!response.ok) {
        const msg =
          response.status === 429
            ? "Muitas solicitações em sequência. Aguarde e tente reenviar."
            : "Falha ao processar sua mensagem. Tente reenviar.";
        setTurns((prev) =>
          prev.map((t) =>
            t.id === turnId ? { ...t, status: "error", errorMessage: msg } : t,
          ),
        );
        return;
      }

      const { finalResponse } = await readChatSseStream(response, (event) => {
        setTurns((prev) =>
          prev.map((t) => {
            if (t.id !== turnId) {
              return t;
            }
            const last = t.progressLabels[t.progressLabels.length - 1];
            if (last === event.label) {
              return t;
            }
            return { ...t, progressLabels: [...t.progressLabels, event.label] };
          }),
        );
      });

      setTurns((prev) =>
        prev.map((t) =>
          t.id === turnId ? { ...t, status: "done", response: finalResponse } : t,
        ),
      );
    } catch {
      setTurns((prev) =>
        prev.map((t) =>
          t.id === turnId
            ? {
                ...t,
                status: "error",
                errorMessage: "Conexão interrompida antes do final da resposta. Tente reenviar.",
              }
            : t,
        ),
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = messageInput.trim();
    if (!trimmed || busy) {
      return;
    }
    setMessageInput("");
    await sendMessage(trimmed);
  }

  function handleNewConversation() {
    if (busy) {
      return;
    }
    setSessionId(createId());
    setTurns([]);
    setMessageInput("");
  }

  return (
    <section aria-labelledby="titulo-chat" className="panel-stack">
      <div className="panel-header">
        <div>
          <h1 id="titulo-chat">Chat de estudo</h1>
          <p className="subtitle">
            Peça flashcards ou questões com base nos documentos que você enviou.
          </p>
        </div>
        <div className="panel-actions">
          <Link href="/documentos" className="btn btn-secondary">
            Documentos
          </Link>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleNewConversation}
            disabled={busy}
          >
            Nova conversa
          </button>
        </div>
      </div>

      <div className="chat-history" aria-live="polite">
        {turns.length === 0 ? (
          <div className="surface-box">
            <p className="field-hint">
              Envie uma mensagem abaixo para gerar flashcards ou questões a partir dos seus
              documentos prontos.
            </p>
          </div>
        ) : (
          turns.map((turn) => {
            const resp = turn.response;
            const itens = resp?.status === "ok" ? (resp.itens ?? []) : [];
            return (
              <div key={turn.id} className="chat-turn">
                <div className="chat-bubble-user">
                  <p className="chat-bubble-label">Você</p>
                  <p className="chat-bubble-text">{turn.userMessage}</p>
                </div>

                {turn.status === "streaming" ? (
                  <div
                    role="status"
                    aria-label="Progresso do processamento"
                    className="progress-box"
                  >
                    <p className="progress-title">Processando sua solicitação...</p>
                    {turn.progressLabels.length > 0 ? (
                      <ol className="progress-list">
                        {turn.progressLabels.map((label, index) => (
                          <li key={`${turn.id}-${index}`}>{label}</li>
                        ))}
                      </ol>
                    ) : null}
                  </div>
                ) : null}

                {turn.status === "error" ? (
                  <div className="chat-error-block">
                    <div role="alert" className="alert">
                      {turn.errorMessage}
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={busy}
                      onClick={() => void sendMessage(turn.userMessage, turn.id)}
                    >
                      Reenviar
                    </button>
                  </div>
                ) : null}

                {turn.status === "done" && resp ? (
                  <div className="chat-response">
                    {resp.status === "ok" ? (
                      <>
                        {resp.mensagem ? (
                          <p className="chat-response-message">{resp.mensagem}</p>
                        ) : null}
                        {itens.length > 0 ? (
                          <div className="study-card-list">
                            {itens.map((item) =>
                              item.conteudo.tipo === "flashcard" ? (
                                <FlashcardCard key={item.item_id} item={item} />
                              ) : (
                                <QuestionCard key={item.item_id} item={item} />
                              ),
                            )}
                          </div>
                        ) : null}
                      </>
                    ) : (
                      <div
                        role={resp.status === "erro" ? "alert" : "status"}
                        className={resp.status === "erro" ? "alert" : "notice"}
                      >
                        {resp.mensagem || "Não foi possível gerar itens para esta solicitação."}
                      </div>
                    )}
                  </div>
                ) : null}
              </div>
            );
          })
        )}
      </div>

      <form onSubmit={handleSubmit} className="surface-box form-stack" noValidate>
        <div className="field">
          <label htmlFor="chat-mensagem">Mensagem</label>
          <textarea
            id="chat-mensagem"
            name="mensagem"
            rows={3}
            value={messageInput}
            onChange={(event) => setMessageInput(event.target.value)}
            placeholder="Ex.: Gere 3 flashcards sobre membrana celular"
            disabled={busy}
          />
        </div>
        <div className="form-actions">
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || messageInput.trim().length === 0}
          >
            {busy ? "Enviando..." : "Enviar"}
          </button>
        </div>
      </form>
    </section>
  );
}
