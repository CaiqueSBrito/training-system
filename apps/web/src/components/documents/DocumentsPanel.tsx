"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { apiClient, ensureCsrfToken, refreshCsrfToken } from "@/api/client";
import { clearCsrfToken } from "@/api/csrf";
import {
  formatDocumentReason,
  formatDocumentState,
  formatFileSize,
  formatUploadRefusalReason,
  validateDocumentFile,
} from "@/api/documentReasons";
import type { components } from "@/api/schema";

type DocumentoPedido = components["schemas"]["DocumentoPedido"];
type RecusaEnvio = components["schemas"]["RecusaEnvio"];

const POLL_INTERVAL_MS = 3000;

function isActiveState(estado: DocumentoPedido["estado"]): boolean {
  return estado === "pendente" || estado === "processando";
}

function stateBadgeClass(estado: DocumentoPedido["estado"]): string {
  switch (estado) {
    case "pronto":
      return "badge badge-ok";
    case "pendente":
    case "processando":
      return "badge badge-pending";
    case "recusado":
    case "falhou":
      return "badge badge-err";
    default:
      return "badge badge-neutral";
  }
}

export function DocumentsPanel() {
  const router = useRouter();
  const routerRef = useRef(router);
  useEffect(() => {
    routerRef.current = router;
  }, [router]);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [documentos, setDocumentos] = useState<DocumentoPedido[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [listError, setListError] = useState<string | null>(null);

  const applyDocumentsResponse = useCallback(
    (
      data: { documentos: DocumentoPedido[] } | undefined,
      response: Response,
    ) => {
      if (response.status === 401) {
        clearCsrfToken();
        routerRef.current.replace("/entrar?sessao_expirada=1");
        return;
      }
      if (response.ok && data) {
        setDocumentos(data.documentos);
        setListError(null);
      } else {
        setListError("Não foi possível carregar a lista de documentos.");
      }
    },
    [],
  );

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    async function fetchInitial() {
      try {
        const { data, response } = await apiClient.GET("/documents", {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!active || controller.signal.aborted) {
          return;
        }
        applyDocumentsResponse(data, response);
      } catch {
        if (active && !controller.signal.aborted) {
          setListError("Falha de conexão ao carregar a lista de documentos.");
        }
      } finally {
        if (active && !controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void fetchInitial();
    return () => {
      active = false;
      controller.abort();
    };
  }, [applyDocumentsResponse]);

  const hasActive = documentos.some((doc) => isActiveState(doc.estado));

  useEffect(() => {
    if (!hasActive) {
      return;
    }
    let active = true;
    let timeoutId: number | null = null;
    let pollController: AbortController | null = null;

    const scheduleNext = () => {
      if (!active) {
        return;
      }
      timeoutId = window.setTimeout(() => {
        if (!active) {
          return;
        }
        const controller = new AbortController();
        pollController = controller;
        void (async () => {
          try {
            const { data, response } = await apiClient.GET("/documents", {
              cache: "no-store",
              signal: controller.signal,
            });
            if (active && !controller.signal.aborted) {
              applyDocumentsResponse(data, response);
            }
          } catch {
            if (active && !controller.signal.aborted) {
              setListError("Falha de conexão ao carregar a lista de documentos.");
            }
          } finally {
            if (pollController === controller) {
              pollController = null;
            }
            if (active) {
              scheduleNext();
            }
          }
        })();
      }, POLL_INTERVAL_MS);
    };

    scheduleNext();

    return () => {
      active = false;
      if (timeoutId !== null) {
        window.clearTimeout(timeoutId);
      }
      pollController?.abort();
    };
  }, [hasActive, applyDocumentsResponse]);

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    if (!file) {
      setSelectedFile(null);
      setError(null);
      return;
    }

    const validationError = validateDocumentFile(file);
    if (validationError) {
      setError(validationError);
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      return;
    }

    setError(null);
    setSelectedFile(file);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile) {
      setError("Selecione um arquivo PDF, DOCX ou Markdown antes de enviar.");
      return;
    }

    const validationError = validateDocumentFile(selectedFile);
    if (validationError) {
      setError(validationError);
      setSelectedFile(null);
      return;
    }

    setUploading(true);
    setError(null);

    try {
      const csrf = await ensureCsrfToken();
      if (!csrf) {
        setError("Não foi possível validar a segurança do envio agora. Tente novamente.");
        return;
      }

      const sendUpload = async (csrfToken: string) => {
        const headers = new Headers();
        headers.set("X-File-Name", encodeURIComponent(selectedFile.name));
        headers.set("X-CSRF-Token", csrfToken);
        return fetch("/api/documents", {
          method: "POST",
          credentials: "same-origin",
          headers,
          body: selectedFile,
        });
      };

      let response = await sendUpload(csrf);

      if (response.status === 403) {
        const refreshed = await refreshCsrfToken();
        if (refreshed) {
          response = await sendUpload(refreshed);
        }
      }

      if (response.status === 401) {
        clearCsrfToken();
        router.replace("/entrar?sessao_expirada=1");
        return;
      }

      if (response.status === 403) {
        setError("Não foi possível validar o envio agora. Tente novamente.");
        return;
      }

      if (response.status === 202) {
        const pedido = (await response.json()) as DocumentoPedido;
        setDocumentos((prev) => [
          pedido,
          ...prev.filter((item) => item.pedido_id !== pedido.pedido_id),
        ]);
        setSelectedFile(null);
        if (fileInputRef.current) {
          fileInputRef.current.value = "";
        }
        return;
      }

      if (
        response.status === 400 ||
        response.status === 413 ||
        response.status === 415 ||
        response.status === 429
      ) {
        let motivo: string | undefined;
        try {
          const payload = (await response.json()) as Partial<RecusaEnvio>;
          motivo = payload.motivo;
        } catch {
          motivo = undefined;
        }
        setError(formatUploadRefusalReason(motivo));
        return;
      }

      setError("Serviço temporariamente indisponível. Tente enviar novamente em instantes.");
    } catch {
      setError("Falha de conexão ao enviar o documento. Tente novamente.");
    } finally {
      setUploading(false);
    }
  }

  return (
    <section aria-labelledby="titulo-documentos" className="panel-stack">
      <div className="panel-header">
        <div>
          <h1 id="titulo-documentos">Documentos</h1>
          <p className="subtitle">
            Envie seus materiais de estudo em PDF, DOCX ou Markdown (até 20 MiB).
          </p>
        </div>
        <Link href="/chat" className="btn btn-secondary">
          Ir para o chat
        </Link>
      </div>

      <form onSubmit={handleSubmit} className="surface-box form-stack" noValidate>
        <div className="field">
          <label htmlFor="documento-arquivo">Selecionar documento</label>
          <input
            ref={fileInputRef}
            id="documento-arquivo"
            name="documento"
            type="file"
            accept=".pdf,.docx,.md,.markdown"
            onChange={handleFileChange}
            disabled={uploading}
          />
          <p className="field-hint">
            Formatos aceitos: PDF, DOCX e Markdown (.pdf, .docx, .md). Tamanho máximo: 20 MiB.
          </p>
        </div>

        {error ? (
          <div role="alert" className="alert">
            {error}
          </div>
        ) : null}

        <div className="form-actions">
          <button type="submit" className="btn btn-primary" disabled={uploading || !selectedFile}>
            {uploading ? "Enviando..." : "Enviar documento"}
          </button>
        </div>
      </form>

      <div className="surface-box">
        <div className="section-header">
          <h2>Seus documentos</h2>
          {hasActive ? (
            <span className="field-hint" role="status" aria-live="polite">
              Atualizando estado automaticamente...
            </span>
          ) : null}
        </div>

        {listError ? (
          <div role="alert" className="alert">
            {listError}
          </div>
        ) : null}

        {loading ? (
          <p className="field-hint" role="status">
            Carregando documentos...
          </p>
        ) : documentos.length === 0 ? (
          <p className="field-hint">Nenhum documento enviado ainda.</p>
        ) : (
          <ul className="doc-list">
            {documentos.map((doc) => {
              const reasonText =
                doc.estado === "recusado" || doc.estado === "falhou"
                  ? formatDocumentReason(doc.motivo)
                  : "";
              return (
                <li key={doc.pedido_id} className="doc-item">
                  <div className="doc-item-main">
                    <span className="doc-name">{doc.nome_arquivo}</span>
                    <span className={stateBadgeClass(doc.estado)}>
                      {formatDocumentState(doc.estado)}
                    </span>
                  </div>
                  <div className="doc-item-meta">
                    <span>{doc.formato.toUpperCase()}</span>
                    <span>{formatFileSize(doc.tamanho_bytes)}</span>
                  </div>
                  {reasonText ? <p className="doc-reason">{reasonText}</p> : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
