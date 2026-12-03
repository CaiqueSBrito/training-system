Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit 61d8d83, 2026-12-03.

## Veredito: **Passou**. LLM-T042-01 está resolvido.

Não li `.env`, não rodei testes e não editei nada.

### Os quatro critérios

**1. Toda chamada ao modelo tem limite — Passou.**
- **E3, E4 e E8, inclusive o reparo do E8:** os agentes ADK recebem `generate_content_config=self._content_config(...)` em `agents.py:254`. Esse método define `max_output_tokens=self.settings.max_output_tokens(stage)` em `agents.py:321-322`. O reparo passa pelo mesmo `generate()` e pelo mesmo runner `E8_{tipo}` (`agents.py:539`). Por isso tem o mesmo teto.
- **E2 (juiz de entrada) e E10 (juiz de saída):** os dois usam `_completion`, que passa `max_tokens=self.settings.max_output_tokens(stage)` em `agents.py:422`.
- **Etapa desconhecida:** `settings.py:184-190` levanta `ValueError` em vez de seguir sem teto. O E8 recebe `max_items * max_item_output_tokens`.

**2. Truncamento falha fechado, sem item parcial e sem vazamento — Passou.**
- **Caminho ADK:** `agents.py:387-389` verifica `finish_reason == MAX_TOKENS` em cada evento antes de ler o texto. Levanta `GenerationError("invalid_output", provider_code="MAX_TOKENS")` sem conteúdo e com `from None`. O código `error_code=MAX_TOKENS` também vira `invalid_output` (`agents.py:154-155`).
- **Caminho LiteLLM:** `agents.py:439-440` rejeita `length`, `MAX_TOKENS` e `max_tokens` antes de devolver o conteúdo. Isso vale mesmo quando o JSON truncado é válido. O texto do provedor nunca entra na exceção.
- **No orquestrador:** o erro é `invalid_output`, não `invalid_json`. Assim, `chat.py:494` o relança e o turno falha. Ele não vai para reparo nem gera omissão com item parcial.

**3. Nenhum caminho aceita limite 0, negativo ou ilimitado — Passou.**
- **Pelo ambiente:** `_positive_int` rejeita valores < 1 e valores não inteiros (`settings.py:100-110`). É usado para os cinco tetos em `settings.py:208-212`.
- **Por construção direta:** `__post_init__` exige `type(valor) is int and valor >= 1` (`settings.py:176-180`). Isso também barra `bool`, `float` e `None`. Para o E8, `max_items >= 1` (`settings.py:173-175`), então o produto é sempre ≥ 1.

**4. A repetição da T-039 não multiplica sem teto — Passou.**
- **Tentativas:** `RetryPolicy` limita `attempts` a 1..10 (`packages/llm/src/training_llm/retry.py:24`). O orçamento de tempo `call_budget(timeout_seconds)` também se aplica (`agents.py:356`).
- **Truncamento não é repetido:** no LiteLLM, a checagem de `finish_reason` fica fora do `retry_async` (`agents.py:427` contra `agents.py:439`). No ADK, `MAX_TOKENS` vem como evento, não como erro HTTP repetível.
- **Reparo:** há no máximo um reparo por turno (`state.repair_used`, `chat.py:495-497`).
- **Número de chamadas E8:** no modo cobertura, é limitado pelas alocações, cuja soma é no máximo `count`, que por sua vez é no máximo `max_items` (`agents.py:526`).
- **Pior caso:** cerca de (alocações + 1) × 10 tentativas × teto, sempre finito.

### Achados
Nenhum que bloqueie.

Um ponto informativo, de baixa severidade e que não é falha: não existe teto superior. `CHAT_MAX_ITEMS` e `GENERATION_*_MAX_OUTPUT_TOKENS` aceitam qualquer inteiro positivo (`settings.py:100-110`, `settings.py:205-212`). Por isso o orçamento do E8 (`settings.py:186-187`) pode ficar muito alto ou passar do máximo que o modelo aceita. Só o operador controla esses valores, o atacante não. Se quiserem, dá para limitar com um máximo explícito.

### O que revisei
- `settings.py` inteiro.
- `agents.py`, linhas 90-571.
- `chat.py`, linhas 450-520 (orquestração do E8 e do reparo).
- A checagem de limites em `training_llm/retry.py`.
- A lista de testes em `test_output_limits_t045.py`. Eles cobrem tetos positivos, escala do E8, orçamento nos caminhos ADK e LiteLLM, truncamento com JSON válido e ausência de conteúdo parcial.
- `contracts/.../geracao.py` só nos limites `max_length` dos campos dos itens, que são uma defesa complementar.

**Checagens para o agente principal rodar:** `uv run pytest packages/generation/tests/test_output_limits_t045.py` e `uv run validar-governanca`.