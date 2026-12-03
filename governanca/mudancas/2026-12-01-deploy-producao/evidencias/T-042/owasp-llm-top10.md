# T-042 — OWASP Top 10 para aplicações com LLM 2025

Revisor: subagente `security-reviewer` (papel `seguranca-llm`, provedor anthropic). A revisão foi somente leitura, na HEAD de 2026-12-03. Os riscos já registrados na T-042 (N1/R7-1, I1/I2, B11, axe, UID 70, 408) não se repetem aqui. Em LLM01 e LLM04, li apenas os trechos que tratam desses riscos e não encontrei regressão.

## Achados

### LLM-T042-01 — Nenhum limite de tokens de saída nas chamadas ao modelo
- **Severidade:** Baixa
- **OWASP:** LLM10:2025 Consumo ilimitado
- **Onde:**
  - `packages/generation/src/training_generation/agents.py:317-320`: `_content_config` devolve só `GenerateContentConfig(temperature=0)`. Esta configuração vale para os agentes ADK E3, E4 e E8 (`:295`).
  - As chamadas `_completion` de E2 e E10 (`agents.py`, chamadas em `input_verdict` e `judge`) também não passam limite. Uma busca por `max_output_tokens|max_tokens` em `packages/generation/src` e `packages/llm/src` não achou nenhuma ocorrência.
- **Como explorar:** um usuário autenticado, dentro da cota de 20 mensagens por janela (`chat.py:146,331`), manda um pedido ou um documento que leva o modelo a escrever textos muito longos. Exemplo: "explicação exaustiva" em cada um dos 5 itens. Os campos de texto do schema não têm `maxLength`, e o schema de resposta limita a forma da saída, não o tamanho. [INFERENCE] O custo e a latência por turno ficam presos ao teto padrão do modelo (muitos milhares de tokens), e não a um orçamento da aplicação. O reparo único e a repetição da T-039 (`call_budget`) multiplicam esse custo. O `chat_turn_timeout_seconds` reduz o efeito, mas não evita que o provedor cobre os tokens já gerados.
- **Correção recomendada:**
  - Adicionar `max_output_tokens` por etapa em `GenerationSettings`, com valores pequenos para E2, E3, E4 e E10 e um valor calculado para E8 a partir de `max_items` vezes o tamanho máximo de um item.
  - Passar o limite em `_content_config` e em `_completion` (`max_tokens`).
  - Pôr `max_length` nos campos de texto de `training_contracts.geracao`.
  - Tratar o `finish_reason=MAX_TOKENS` como `GenerationError("invalid_output")`, para a falha continuar fechada.
- **Papel dono:** `rag-geracao`; o ajuste nos contratos fica com `contratos`.

## Caminhos revisados

- `packages/generation/src/training_generation/agents.py`: nonce de delimitação, montagem dos prompts de E2, E3, E4, E8 e E10, agentes ADK.
- `packages/generation/src/training_generation/chat.py:300-378,505-520`: ordem E1 → cota → E2 → E3, falha fechada.
- `packages/retrieval/src/training_retrieval/service.py`: filtro `owner_id`, `authorize_points`, vizinhos.
- `packages/retrieval/src/training_retrieval/reranker.py`.
- `packages/ingestion/src/training_ingestion/indexing.py`: juiz de injeção sobre título, seção e texto; payload e remoção por dono.
- `packages/contracts/src/training_contracts/chat.py`.
- `packages/observability/src/training_observability/spans.py` e `generation/tests/test_observability_t040_llm_privacy.py`.
- `apps/api/src/training_api/chat_routes.py`, `chat_body.py`.
- `apps/api/Dockerfile`, `apps/worker/Dockerfile` e `infra/compose.prod.yaml` (variáveis de modo offline).
- `apps/web/src`: busca por renderização de HTML.

## Cobertura

| Item | Status | Evidência / motivo |
| --- | --- | --- |
| LLM01 Injeção de prompt direta | Passou | O E2 roda antes de qualquer geração e falha fechado (`chat.py:343-350`). A mensagem vai como dado JSON (`agents.py:466,477,507`). Os agentes usam `include_contents="none"`. |
| LLM01 Injeção indireta (documentos) | Passou | O juiz de injeção da ingestão recebe título, `section_path` e texto (`indexing.py:75-79`). O contexto de E8 e E10 fica entre marcadores com nonce de 96 bits, conferido contra os textos (`agents.py:243-247,506-514,547-548`). O `section_path` fica fora dessa conferência, mas um nonce aleatório de 96 bits não pode ser adivinhado. |
| LLM02 Vazamento de informação sensível | Passou | A recuperação filtra `owner_id` no Qdrant (`service.py:184-185`) e reautoriza no Postgres (`service.py:132-137,247`). Os spans levam só o nome e a versão do prompt (`spans.py:79-83`), e há teste de privacidade dos spans do ADK (T-040). A chave fica só no cliente (`agents.py:302-310`). |
| LLM03 Cadeia de suprimentos | Passou | O reranker tem revisão fixada e `trust_remote_code=False` (`reranker.py:11,44`), conferida no build (`apps/api/Dockerfile:51`). `HF_HUB_OFFLINE` e `TRANSFORMERS_OFFLINE` estão ativos nas imagens e no compose. |
| LLM04 Envenenamento de dados e índice | Passou | Só trechos aprovados pelo juiz são indexados; o payload e a remoção conferem o dono (`indexing.py:149-189`). Os documentos não alimentam treino. O ponto N1/R7-1 já está registrado. |
| LLM05 Tratamento impróprio da saída | Passou | A saída é validada por Pydantic com schema (`agents.py:520-523`). Não há `dangerouslySetInnerHTML` nem `innerHTML` em `apps/web/src`; a renderização é em texto puro (ADR-0018). |
| LLM06 Agência excessiva | Passou | Os agentes ADK têm `tools=[]` e não podem transferir controle para outros agentes (`agents.py:291-293`). Eles não alteram estado; quem persiste é o orquestrador. |
| LLM07 Vazamento do prompt de sistema | Passou | O prompt de sistema não guarda segredos, e o `InstructionProvider` não aplica injeção de estado (`agents.py:322-327`). Os erros externos passam por lista fechada (`_known_code`). |
| LLM08 Fraquezas de vetores e embeddings | Passou | Índice de payload `owner_id` (`indexing.py:126`), filtro obrigatório na busca e nos vizinhos (`service.py:241`) e autorização na fonte autoritativa (Postgres). |
| LLM09 Desinformação | Passou | As citações são conferidas contra o contexto (`agents.py:537-541`). O E10 exige veredito para todos os itens e falha fechado (`agents.py:557-558`), com um único reparo. |
| LLM10 Consumo ilimitado | Falhou | Cota de turnos durável (`chat.py:331`), teto de caracteres de entrada (`chat.py:322-325`), corpo de até 256 KiB (`chat_body.py:7`), `max_items` (`agents.py:502`) e orçamento de repetição da T-039. Falta o limite de tokens de saída (LLM-T042-01). A cota de envios e o 408 já estão registrados. |

## Resumo

Um achado novo (LLM-T042-01, Baixa) e nenhuma regressão nas correções anteriores. Itens que passaram: 10 linhas da tabela (LLM01 a LLM09, com LLM01 em duas linhas). Item que falhou: LLM10, por causa de LLM-T042-01.

---

Para fechar: o arquivo acima ainda precisa ser gravado em `evidencias/T-042/owasp-llm-top10.md`, e a correção LLM-T042-01 precisa de tarefa própria (papel `rag-geracao`) com revisão de outro provedor.