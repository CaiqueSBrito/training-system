"use client";

import { useState } from "react";
import type { components } from "@/api/schema";

type ItemLineage = components["schemas"]["ItemLineage"];

interface ItemSourcesProps {
  itemId: string;
}

function extractItemLineage(payload: unknown): ItemLineage | null {
  if (typeof payload !== "object" || payload === null) {
    return null;
  }
  const record = payload as Record<string, unknown>;
  if (typeof record.lineage === "object" && record.lineage !== null) {
    return record.lineage as ItemLineage;
  }
  if (Array.isArray(record.citations)) {
    return payload as ItemLineage;
  }
  return null;
}

export function ItemSources({ itemId }: ItemSourcesProps) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [lineage, setLineage] = useState<ItemLineage | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleToggle() {
    if (open) {
      setOpen(false);
      return;
    }

    setOpen(true);
    if (lineage) {
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`/api/lineage/items/${encodeURIComponent(itemId)}`, {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
      });

      if (!response.ok) {
        setError("Não foi possível carregar as fontes deste item.");
        return;
      }

      const raw = (await response.json()) as unknown;
      const parsed = extractItemLineage(raw);
      if (!parsed) {
        setError("Não foi possível interpretar as fontes deste item.");
        return;
      }
      setLineage(parsed);
    } catch {
      setError("Falha de conexão ao carregar as fontes.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="sources-block">
      <button
        type="button"
        className="btn btn-secondary btn-sm"
        aria-expanded={open}
        onClick={handleToggle}
      >
        {open ? "Ocultar fontes" : "Ver fontes"}
      </button>

      {open ? (
        <div className="sources-box" aria-live="polite">
          {loading ? <p className="field-hint">Carregando fontes...</p> : null}
          {error ? (
            <div role="alert" className="alert">
              {error}
            </div>
          ) : null}
          {lineage ? (
            lineage.citations.length > 0 ? (
              <ul className="sources-list">
                {lineage.citations.map((citation) => (
                  <li key={citation.citation_id} className="source-item">
                    <div className="source-meta">
                      <span>Documento: {citation.document_id}</span>
                      {citation.page != null ? <span>Página {citation.page}</span> : null}
                      {citation.section_path && citation.section_path.length > 0 ? (
                        <span>Seção: {citation.section_path.join(" › ")}</span>
                      ) : null}
                    </div>
                    <blockquote className="source-evidence">{citation.evidence}</blockquote>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="field-hint">Nenhuma fonte disponível para este item.</p>
            )
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
