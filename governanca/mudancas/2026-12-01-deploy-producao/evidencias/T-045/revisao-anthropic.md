# T-045 — revisão anthropic (DEP-LLM-001)

Revisor: anthropic (Claude Code, worker Orca, despacho `ctx_5bb1c249b377`), 2026-12-03. Somente leitura, exceto este arquivo.
Objeto: commit `61d8d83` (autor openai): `packages/generation/src/training_generation/{settings.py,agents.py}`, `packages/contracts/src/training_contracts/geracao.py`, `packages/generation/tests/test_output_limits_t045.py` e `evidencias/T-045/`.

**Veredito: Reprovado.** Um achado bloqueante (A1) é de coerência entre o orçamento de E8 e o `max_length`. O resto está correto ou é ressalva.

## Verificações

| Critério | Status | Base |
| --- | --- | --- |
| Limite em E2 (LiteLLM) | Passou | `_completion` envia `max_tokens=settings.max_output_tokens(stage)` (agents.py:422); teste `test_litellm_budget_and_truncation_even_with_valid_json[E2-*]` |
| Limite em E3, E4, E8 (ADK) | Passou | `_content_config(stage)` põe `max_output_tokens` em cada `LlmAgent` (agents.py:297, 318-322); o teste com Runner real confere o valor no `llm_request` |
| Limite em E10 (LiteLLM) | Passou | Mesmo `_completion`; o teste cobre E10 |
| Limite no caminho de reparo | Passou | O reparo de E8 (itens reprovados) e o reparo de JSON (chat.py:493-500, 583) reutilizam os agentes `E8_flashcard`/`E8_question`, com o mesmo `generate_content_config`. Não existe outra chamada a modelo de linguagem fora de `agents.py` (grep em `packages/` e `apps/`: só embeddings) |
| Etapa sem limite implícito | Passou | `max_output_tokens` levanta `ValueError` para etapa desconhecida; `__post_init__` exige inteiro positivo |
| `MAX_TOKENS` do ADK vira `invalid_output` sem item parcial | Passou | `finish_reason == MAX_TOKENS` é testado em cada evento, antes de `error_code` e de `is_final_response` (agents.py:387-389); `_event_error("MAX_TOKENS")` agora dá `invalid_output` e não `blocked`. Como E8 levanta `invalid_output` e não `invalid_json`, o orquestrador não tenta o reparo de JSON: o turno falha fechado |
| Equivalentes do LiteLLM | Passou | `length`, `MAX_TOKENS` e `max_tokens` são recusados antes do conteúdo, mesmo com JSON válido. Conferido no LiteLLM 1.109.1 instalado: `core_helpers.py` mapeia `"max_tokens"→"length"` (Anthropic/OpenRouter) e `"MAX_TOKENS"→"length"` (Gemini) |
| Prompts e modelos inalterados | Passou | O commit não toca `prompts/`, `.env.example`, compose nem modelos; `GenerateContentConfig` mantém `temperature=0` |
| `max_length` no contrato e no schema | Passou | Os seis campos (front 2000, back 4000, stem 2000, explanation 4000, cada option 1000, evidence 1000) aparecem na validação e no `maxLength` do schema de E8. `ContextChunk.text` não é afetado |
| Valor de E8 suficiente para `max_items` itens válidos de tamanho máximo | **Falhou** | Ver A1 |
| Casos congelados íntegros | Passou | `sha256sum -c casos.sha256`: OK; os caminhos tocados não têm alteração fora do commit |
| Testes novos (uma execução) | Passou | `uv run --no-sync pytest -q packages/generation/tests/test_output_limits_t045.py`: **30 passed in 4.04s** |
| Comportamento real nos provedores (aceitação do teto, tokens de raciocínio) | Bloqueado | Sem chamada real nesta revisão, e o diff RAGAS do executor também está Bloqueado (crédito da OpenRouter) |

## Achados

### A1 — bloqueante: o teto por item não cobre um item válido de tamanho máximo

`max_item_output_tokens=2048` é menor que um único item que o contrato aceita:

- Question no máximo, com o mínimo de 2 alternativas e 1 citação: 2000 + 2×1000 + 4000 + 1000 = 9000 caracteres de texto. Com 4 alternativas: 11000. Em português, cerca de 3,5 a 4 caracteres por token, mais o JSON. Isso dá cerca de 2300 a 3200 tokens, acima de 2048.
- Flashcard no máximo com 1 citação: 7000 caracteres, cerca de 1800 a 2100 tokens. Fica no limite com uma citação e passa com duas.
- `options` e `citations` não têm `max_length` de cardinalidade, então o tamanho de um item válido não tem teto. Nenhum valor de `max_item_output_tokens` garante o critério enquanto isso valer.

Consequência: com `count == max_items` e itens longos, mas válidos, E8 é cortado, e o turno inteiro falha como `invalid_output`. A falha é fechada (não há risco de segurança), mas descarta saída legítima, e o critério do despacho pede o contrário. O relatório do executor admite isso ("não garantia de que todos os campos no máximo cabem simultaneamente"), mas a admissão não cumpre o critério.

Correção sugerida (decisão do orquestrador/humano):
(a) Reduzir os `max_length` a valores pedagógicos realistas e limitar a cardinalidade (por exemplo `options` ≤ 6, `citations` ≤ 3). Depois, derivar `max_item_output_tokens` do pior caso, com folga para JSON e escapes.
(b) Ou aumentar `max_item_output_tokens` (cerca de 4096 a 6144), respeitando o teto de saída do modelo (ver A3).

Em qualquer das opções, convém um teste que gere o pior item válido, conte os caracteres serializados e confira que cabe no orçamento por uma razão conservadora de caracteres por token.

### A2 — ressalva: tokens de raciocínio consomem o mesmo teto

O modelo padrão é `gemini-3.1-flash-lite` (E2, E3, E4, E8). O código já filtra `p.thought`, ou seja, prevê partes de raciocínio. Na API Gemini, os tokens de raciocínio contam dentro de `max_output_tokens`. Nenhuma configuração de raciocínio (`thinking_config`) foi fixada. Os tetos pequenos, E2=512 e E3=1024, podem esgotar no raciocínio e cair em `MAX_TOKENS` com a resposta legítima vazia ou cortada. A falha continua fechada, mas o turno é recusado. Isto não foi provado nem refutado: os testes dublam o transporte. É preciso uma chamada real por etapa, ou fixar `thinking_config` (o que muda parâmetro de geração e entra na trilha LLM).

### A3 — ressalva: falta teto superior para E8

`max_items * max_item_output_tokens` não é limitado pelo máximo de saída do modelo. Em produção, `CHAT_MAX_ITEMS=10` dá 20480, e o padrão de código, 20, dá 40960. Com `CHAT_MAX_ITEMS` alto, ou com A1(b), o valor passa da capacidade do modelo. O resultado seria um 400 do provedor em toda geração (falha fechada, porém total). Sugestão: validar na configuração um teto máximo para E8.

### A4 — ressalva: E10 é fixo e não acompanha `max_items`

E10 julga até `max_items` itens numa chamada, com 4096 tokens, e `OutputJudgeVerdict.motivo` não tem limite de tamanho. Com 20 itens reprovados e motivos longos, o corte recusa o lote inteiro. Sugestão: escalar E10 por item, como em E8, ou pôr `max_length` em `motivo`. Isso, porém, está fora do escopo de contracts autorizado na T-045.

### A5 — ressalva: compatibilidade com itens já persistidos

O histórico de `gerar_mais` (`chat.py:364`, `validar_item(record['content'])`) e a leitura de linhagem (`training_lineage/chat.py:291`) revalidam itens gravados contra os contratos novos. Um item entregue antes da T-045 com um campo acima do limite derruba a continuação daquela conversa. Antes do primeiro deploy o impacto é baixo; convém registrar a decisão.

## Observações sem achado

- `chave.split("_")[0]` resolve `E8_flashcard`/`E8_question` para `E8` corretamente.
- `provider_code="MAX_TOKENS"` pertence à lista fechada; nenhum valor externo vaza para o span.
- A troca de `blocked` por `invalid_output` para `MAX_TOKENS` muda a categoria registrada em auditoria, mas não muda o resultado ao usuário (recusa).

## O que falta

Corrigir A1, decidir sobre A2 a A5, e fazer o diff RAGAS e uma chamada real por etapa (hoje Bloqueados). Revisão google do trecho de `packages/contracts` e revisão `seguranca-llm` seguem a cargo do coordenador.
