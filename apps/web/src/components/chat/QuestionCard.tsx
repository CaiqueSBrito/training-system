"use client";

import { useState } from "react";
import type { components } from "@/api/schema";
import { ItemSources } from "./ItemSources";

type DeliveredItem = components["schemas"]["DeliveredItem"];
type Question = components["schemas"]["Question"];

interface QuestionCardProps {
  item: DeliveredItem;
}

export function QuestionCard({ item }: QuestionCardProps) {
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);

  if (item.conteudo.tipo !== "question") {
    return null;
  }

  const question: Question = item.conteudo;
  const answered = selectedIndex !== null;
  const isCorrect = answered && selectedIndex === question.correct_index;
  const correctOptionText = question.options[question.correct_index] ?? "";

  return (
    <article className="study-card" aria-label="Questão">
      <div className="study-card-header">
        <span className="badge badge-info">Questão</span>
        <span className="badge badge-neutral">Bloom: {question.bloom_level}</span>
      </div>

      <p className="study-card-text">{question.stem}</p>

      <div className="option-list" role="group" aria-label="Alternativas">
        {question.options.map((option, idx) => {
          const isSelected = selectedIndex === idx;
          const isOptionCorrect = idx === question.correct_index;
          let extraClass = "";
          if (answered) {
            if (isOptionCorrect) {
              extraClass = " option-correct";
            } else if (isSelected) {
              extraClass = " option-wrong";
            }
          }
          return (
            <button
              key={idx}
              type="button"
              className={`option-btn${extraClass}`}
              aria-pressed={isSelected}
              onClick={() => setSelectedIndex(idx)}
            >
              {option}
            </button>
          );
        })}
      </div>

      {answered ? (
        <div
          className={isCorrect ? "feedback-box feedback-ok" : "feedback-box feedback-err"}
          aria-live="polite"
        >
          <p className="feedback-title">{isCorrect ? "Correto!" : "Incorreto."}</p>
          <p className="feedback-correct">Resposta correta: {correctOptionText}</p>
          <p className="feedback-explanation">{question.explanation}</p>
        </div>
      ) : null}

      <ItemSources itemId={item.item_id} />
    </article>
  );
}
