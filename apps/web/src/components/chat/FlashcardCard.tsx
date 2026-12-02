"use client";

import { useState } from "react";
import type { components } from "@/api/schema";
import { ItemSources } from "./ItemSources";

type DeliveredItem = components["schemas"]["DeliveredItem"];
type Flashcard = components["schemas"]["Flashcard"];

interface FlashcardCardProps {
  item: DeliveredItem;
}

export function FlashcardCard({ item }: FlashcardCardProps) {
  const [flipped, setFlipped] = useState(false);

  if (item.conteudo.tipo !== "flashcard") {
    return null;
  }

  const card: Flashcard = item.conteudo;

  return (
    <article className="study-card" aria-label="Flashcard">
      <div className="study-card-header">
        <span className="badge badge-info">Flashcard</span>
        <span className="badge badge-neutral">Bloom: {card.bloom_level}</span>
      </div>

      <div className="study-card-body">
        <p className="study-card-label">{flipped ? "Verso" : "Frente"}</p>
        <p className="study-card-text">{flipped ? card.back : card.front}</p>
      </div>

      <div className="study-card-actions">
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => setFlipped((prev) => !prev)}
        >
          {flipped ? "Mostrar frente" : "Virar cartão"}
        </button>
      </div>

      <ItemSources itemId={item.item_id} />
    </article>
  );
}
