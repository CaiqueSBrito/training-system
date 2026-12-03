# T-045 — DEP-LLM-001 / C7

Executor: openai; despacho `ctx_4872033e66f4`; 2026-12-03.

Implementação e prova focal: **Passou**. Aceite final e revisões independentes: **Não executado**, a cargo do coordenador.

## Casos primeiro e autorização

O despacho autorizou G3 por delegação do humano e a sequência casos novos → implementação → uma prova focal final. Foi escrito primeiro `packages/generation/tests/test_output_limits_t045.py`; o hash foi gravado em `casos.sha256` antes do código de aplicação e conferido intacto depois da prova. Nenhum teste preexistente, caso congelado ou frontmatter foi alterado. Não houve execução intermediária de teste, build ou lint.

## Alteração

`GenerationSettings` aceita inteiros positivos por etapa e os lê do ambiente:

| Variável | Padrão (tokens) |
| --- | --- |
| `GENERATION_E2_MAX_OUTPUT_TOKENS` | 512 |
| `GENERATION_E3_MAX_OUTPUT_TOKENS` | 1024 |
| `GENERATION_E4_MAX_OUTPUT_TOKENS` | 2048 |
| `GENERATION_E10_MAX_OUTPUT_TOKENS` | 4096 |
| `GENERATION_MAX_ITEM_OUTPUT_TOKENS` | 2048 por item |

E8 calcula `max_items * max_item_output_tokens`: com `CHAT_MAX_ITEMS=20`, teto de 40960 tokens. O mesmo teto vale para geração inicial e reparos nos dois tipos de item. É um orçamento operacional, incluindo a serialização, não uma estimativa exata da tokenização nem garantia de que todos os campos no máximo cabem simultaneamente; alternativas e citações mantêm suas cardinalidades anteriores. A validação continua individual em E9.

Os agentes ADK recebem `max_output_tokens` em `_content_config` e os juízes LiteLLM recebem `max_tokens` em `_completion`. Nenhum prompt, modelo, dependência ou credencial foi alterado. Os textos dos itens têm `max_length` no contrato e no schema enviado ao modelo, conforme `escopo-contracts.txt` (autorização pontual; revisão google pendente).

Eventos ADK com `finish_reason=MAX_TOKENS` (com ou sem `error_code`) e códigos ADK `MAX_TOKENS` viram `GenerationError(kind="invalid_output")`. LiteLLM trata `length`, `MAX_TOKENS` e `max_tokens` igualmente. O corte é verificado antes de devolver o texto mesmo quando o conteúdo recebido é JSON válido, sem entrega parcial ou repetição de transporte motivada por truncamento.

## Evidência

| Item | Status | Evidência |
| --- | --- | --- |
| DEP-LLM-001: tetos configuráveis e positivos; E8 proporcional ao máximo de itens | Passou | Casos novos de settings, ADK real com transporte Gemini dublado e LiteLLM dublado; `pytest.txt` |
| DEP-LLM-001: textos nos limites aceitos e um caractere acima recusado, schema com maxLength | Passou | Seis campos, incluindo cada alternativa e a evidência da citação; `pytest.txt` |
| DEP-LLM-001: truncamento fechado nos dois transportes | Passou | E3/E4/E8 flashcard/E8 question com finish_reason; E2/E10 com `length` e `MAX_TOKENS`; sem retorno parcial; `pytest.txt` |
| Regressão focal dos agentes, validação, prompts e contratos de itens | Passou | Mesma execução, `pytest.txt`: **202 passed in 7.02s**, exit 0 |
| Integridade dos casos novos congelados | Passou | `sha256sum -c casos.sha256`: OK |
| Validador de governança de início de sessão | Passou | `uv run validar-governanca`: 10 mudanças, 47 tarefas, 65 requisitos; não representa verificação final das alterações paralelas |
| Avaliação comparativa RAGAS de qualidade | Bloqueado | Sem baseline antes da mudança e comparação correspondente para este limite; não executada avaliação externa nesta frente, cujo despacho limitou a prova a uma focal única; qualidade com modelos reais não comprovada |
| Revisões anthropic, google do contrato e segurança LLM | Não executado | Devem ser despachadas pelo coordenador; o executor não fez revisão independente |

Comando único de prova (sem acesso a provedor externo):

```sh
uv run --no-sync pytest -q packages/generation/tests/test_output_limits_t045.py packages/generation/tests/test_geracao_settings.py packages/generation/tests/test_geracao_agentes.py packages/generation/tests/test_geracao_validacao.py packages/generation/tests/test_geracao_prompts.py packages/contracts/tests/test_itens.py packages/contracts/tests/test_geracao_bruta.py
```

Os dublês estão restritos a arquivos de teste e substituem transportes externos. Esta evidência não prova a aceitação dos tetos pelos provedores remotos ou a ausência de regressão de qualidade. Tetos demasiado pequenos podem recusar saídas legítimas; configurações maiores que a capacidade do modelo podem receber erro do provedor, mantendo falha fechada.

Nenhum commit, push, merge ou deploy. Arquivos de outras frentes preservados. Restam as revisões, decisão sobre a avaliação comparativa e registro de evidências/gates pelo coordenador.
