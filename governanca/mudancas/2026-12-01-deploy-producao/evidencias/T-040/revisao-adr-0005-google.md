# Revisão `google` da emenda à ADR-0005 — T-040

Revisor: `google` (worker Orca `task_6553432863d7`, dispatch `ctx_b8f6d5057575`) | Data: 2026-12-02  
Commit revisado: `eae8c50` (`docs/adr/0005-observabilidade-langfuse-otel.md`, `docs/README.md`; autor `anthropic`).  
Fontes conferidas: `governanca/mudancas/2026-12-01-deploy-producao/tarefas/T-040.md`, `governanca/specs/chat/spec.md` (`OBS-TRC-001`, `OBS-TRC-002`, `OBS-LIN-001`), `docs/adr/0004-guardrails-e-juizes.md`, `packages/observability/pyproject.toml` e `uv.lock`.  
Escopo: revisão estática somente leitura (sem testes, sem commit e sem editar outros arquivos).

## Veredito

**Aprovado.** A emenda de 2026-12-02 em `docs/adr/0005-observabilidade-langfuse-otel.md` é fiel à decisão registrada na T-040, coerente com `OBS-TRC-001` e com a ADR-0004, não introduz dependência nova e preserva integralmente o texto original da ADR aceita.

## Conferência ponto a ponto

| Critério | Evidência (`arquivo:linha`) | Status |
| --- | --- | --- |
| **Fidelidade à decisão registrada na T-040** | `docs/adr/0005-observabilidade-langfuse-otel.md:3,18` corresponde integralmente a `governanca/mudancas/2026-12-01-deploy-producao/tarefas/T-040.md:42`: delegação do humano em 2026-12-02; motivo de minimização de dados (LGPD, art. 6º, III) por `GoogleADKInstrumentor` gravar `input.value`/`output.value` com trechos de documentos; uso de `TraceConfig(hide_inputs=True, hide_outputs=True)` em produção; manutenção de spans, hierarquia, tempos, versões de prompt e atributos de etapa; padrão sem mascaramento fora da produção. | Conforme |
| **Sem dependência nova** | `uv.lock` confirma `openinference-instrumentation` já instalada como dependência direta de `openinference-instrumentation-google-adk` (`1.1.6`), declarada em `packages/observability/pyproject.toml:8`. | Conforme |
| **Coerência com `OBS-TRC-001` (spec `chat`)** | `governanca/specs/chat/spec.md:109-120` exige trace `chat_turn` com spans de E1 a E12, `user_id`, `session_id` e `chat_turn_id` nos metadados (`OBS-TRC-001`), tolerância a Langfuse indisponível (`OBS-TRC-002`) e linhagem navegável no Postgres (`OBS-LIN-001`). Nenhum requisito exige gravar conteúdo de entrada/saída nos spans do Langfuse; a emenda preserva todos os atributos e a hierarquia de etapas. | Conforme |
| **Coerência com a ADR-0004** | `docs/adr/0004-guardrails-e-juizes.md:11-25` não é contrariada (juízes, guardrails, rubricas e calibração permanecem inalterados) e a ocultação de `input.value`/`output.value` em produção reforça a contenção contra exposição de system prompt (`LLM07`) e conteúdo de documentos fora da linhagem. | Conforme |
| **Preservação do texto original** | `git show eae8c50 -- docs/adr/0005-observabilidade-langfuse-otel.md` mostra que todo o texto original de `## Decisão` (linhas 5–11) e `## Consequências` (linhas 13–17, inclusive o item em aberto) foi mantido intacto; a emenda foi adicionada em bloco citado na linha 18, com menção na linha `Estado:` (linha 3) e reflexo coerente no índice `docs/README.md:16`. | Conforme |

## Achados

Nenhum achado.
