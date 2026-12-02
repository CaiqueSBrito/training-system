# Reavaliação anthropic — T-037 R2

Revisor: anthropic (Claude Code, worker Orca `task_825e0c85fddf`, dispatch `ctx_16883a57274b`). Reavaliação somente de leitura do commit `b286b35` (autor openai), comparado com `revisao-anthropic.md` (N1–N4, R1, R2, O1–O3) e com as observações 1 e 2 de `revisao-seguranca-llm.md`. O único arquivo escrito foi este. Nenhum commit.

Lido: `resultado-r2.md`, `alteracao-caso-r2.txt`, `casos-antes-r2.json`, `casos-intactos-r2.txt`, o diff de `b286b35` em `apps/api/src`, `apps/api/tests`, `apps/api/README.md` e `.env.example`, o frontmatter atual da `T-037.md`, a emenda do item 7 da ADR-0017 e a linha 79 de `deploy-producao/design.md`.

## Veredito

**Aprovado quanto ao conteúdo da R2.** N1–N4 foram corrigidos e as duas observações da `seguranca-llm` foram atendidas sem abrir desvio no CSRF. As ressalvas R1 e R2 da revisão anterior também foram tratadas, por outros papéis. **Mas a prova desta reavaliação teve status `Falhou`:** 2 erros de setup na suíte, num arquivo e num fixture que a R2 não alterou (veja "Execução"). Antes do aceite, esses dois casos precisam de uma rodada limpa, autorizada pelo coordenador.

## Execução nesta reavaliação

| Verificação | Status | Detalhe |
| --- | --- | --- |
| `uv run pytest apps/api -q`, uma execução, com `API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET` distintos, efêmeros e válidos (`secrets.token_urlsafe(32)`, 43 bytes cada, valores não registrados) | **Falhou** | `217 passed, 2 errors in 220.10s`, exit 1. Os erros: `test_api_chat_review_r5.py::test_R3_drain_beyond_deadline_logs_and_N5_clears_loop` e `::test_R4_cancelled_turn_uses_timestamp_instant_not_iso_sort`, os dois em **ERROR** (setup), não em FAILED. A execução foi única: não repeti para obter sucesso. |
| Causa provável dos 2 erros | Não executado (diagnóstico) | Só guardei o resumo da saída. A linha de erro do setup não foi capturada, então a causa não está confirmada. Os dois casos dependem do fixture `chat_box`, que sobe um Qdrant descartável em Docker (`api_chat_support.py:85-104`, prazo de 30 s) e faz uma ingestão real. Durante a execução, havia contêineres de outros workers no mesmo Docker (`test-t028-qdrant-*`, `test-web-estudo-qdrant-*`, `ts-t033-dep-prx-*-api-1`), e a suíte levou 220 s, contra 113 s na revisão anterior. Nem `api_chat_support.py` nem `test_api_chat_review_r5.py` mudaram (hashes iguais à baseline), e `chat_box` não passa pelo código alterado na R2 além do login. A hipótese mais provável é disputa de ambiente, mas fica **sem confirmação**. |
| `apps/api` no working tree igual a `b286b35` | Passou | `git diff --stat b286b35 -- apps/api` vazio. |
| Hashes contra `casos-antes-r2.json` (20 arquivos) | Passou | 19 iguais. O único diferente é `test_api_csrf_recuperacao.py`, cujo hash atual `e5e9b7bf…59d6c` é o "novo" de `alteracao-caso-r2.txt` e o mesmo que está em `casos_aprovados` no frontmatter. Os hashes congelados da T-024, T-025, T-026 e T-029 e os outros dois casos da T-037 (`7e8339db…`, `30ef0b9c…`) conferem. |
| Alteração do caso congelado | Passou | O diff de `b286b35` em `test_api_csrf_recuperacao.py` tem só as duas expectativas autorizadas na mensagem Orca `msg_afd4698c86d3`: o rótulo `csrf-v1:` no HMAC esperado e os exemplos de segredo válidos com 32 bytes ou mais. Nenhuma asserção ficou mais fraca. |

## Conferência N1–N4

| Item | Status | Evidência |
| --- | --- | --- |
| N1: vaga liberada na desconexão e no cancelamento | Passou | Novo `test_N1_desconexao_cancelamento_libera_dono_e_vaga[disconnect|cancel]`, com semáforo de 1 vaga. Na desconexão no meio do corpo, a resposta é 503 `no-store`. No cancelamento da tarefa, o dono está no conjunto antes e o caso exige `CancelledError`. Nos dois, o conjunto termina vazio, `acquire(blocking=False)` volta a funcionar, `counts == (0,0,0)` e o envio seguinte dá 202. O produto não mudou nesse caminho, o que confirma a inspeção anterior do `finally`. Os dois casos passaram na minha execução. |
| N2: `format: uuid` no OpenAPI | Passou | `Annotated[str, Path(json_schema_extra={'format': 'uuid'})]`. O caso `test_N2_…` exige `type: string`, `format: uuid` e o 404 para valor que não é UUID. O 404 igual para malformado, inexistente e de outro dono continua coberto em `test_api_documentos_nits.py`. |
| N3: README | Passou | `apps/api/README.md` documenta `API_CSRF_SECRET` (mínimo de 32 bytes, diferente do segredo de tentativas, igual em todas as réplicas, a API não sobe sem ele), `GET /auth/csrf` (200, 401, 403, 405 e `no-store`), o rótulo `csrf-v1:`, a compatibilidade e o efeito de rotacionar o segredo (registra O1 da revisão anterior), o prazo do corpo, o limite por dono e o risco residual. Também corrige dois textos desatualizados (`API_COOKIE_SECURE=false` é recusado; chaves de tentativa usam HMAC). |
| N4: prefixo `API_` | Passou | O nome canônico passou a ser `API_DOCUMENTS_BODY_TIMEOUT_SECONDS`, tanto em `.env.example` quanto no README. O alias legado ficou num mapa explícito (`LEGACY_API_KEYS`), e o nome canônico ganha por `setdefault` tanto no arquivo quanto no ambiente. O caso `test_N4_…` cobre a prioridade, e `test_A1_prazo_configuravel`, intacto, cobre o alias. |

## Observações da `seguranca-llm`

### Segredo com pelo menos 32 bytes e diferente do segredo de tentativas

- `__post_init__` recusa `len(csrf_secret.encode('utf-8')) < 32` e recusa segredo igual a `attempt_key_secret` (comparação com `compare_digest`). A validação vale tanto para o construtor quanto para `from_env` e para `csrf_secret()` do ambiente. **Passou.**
- Casos cobrindo: limite em bytes (31 e 32 com ASCII, 15 e 16 com `ç` de 2 bytes), segredos iguais recusados, segredo curto no ambiente recusado. **Passou.**
- Limite: a regra "diferente" só pega igualdade exata. Um valor quase igual é aceito, mas como os dois segredos são gerados aleatoriamente e de forma independente (README e runbook), isso basta.

### Prefixo `csrf-v1:` com compatibilidade e sem bypass

- `session_csrf` agora calcula `HMAC-SHA256(segredo, b"csrf-v1:" + token)`. A verificação em `csrf.py` não mudou: continua com os dois `compare_digest` sobre digests de tamanho fixo, combinados com `|`. **Passou.**
- **Sem bypass:** o caminho derivado só aceita o token com rótulo. O HMAC sem rótulo, emitido pela versão `1ddf10d`, só é aceito pelo caminho `stored_valid`, isto é, quando é exatamente o digest guardado **daquela** sessão. Esse caminho já existia, e a R2 não acrescenta nenhuma forma de aceitar um token que a sessão não tenha emitido. Um token sem rótulo de outra sessão continua dando 403, já que o digest guardado é o da própria linha. **Passou.**
- **Compatibilidade:** o caso `test_csrf_sem_rotulo_pre_upgrade_continua_valido` grava o digest do HMAC sem rótulo e confere que a recuperação devolve o token com rótulo, diferente do antigo, que os dois passam pelo CSRF (422 do corpo, que só é alcançado depois da checagem) e que o antigo ainda permite logout (204). O token aleatório anterior a `1ddf10d` segue coberto por `test_AUT_CSR_002_csrf_anterior_ao_upgrade_preservado`. **Passou.**

## Situação das ressalvas da revisão anterior

- **R1 (ADR-0017):** tratada. O item 7 ganhou a "Emenda de 2026-12-01" com a derivação por HMAC, `GET /auth/csrf`, `API_CSRF_SECRET` e a compatibilidade com tokens guardados. Pendência menor, do papel `arquiteto`: a emenda não cita o rótulo `csrf-v1:` nem a validação de 32 bytes e de diferença, introduzidos nesta R2.
- **R2 (deploy):** tratada. `deploy-producao/design.md:79` lista `API_CSRF_SECRET` nas variáveis e nos segredos da `api`. Pendência menor, do dono desse design: a linha 87 ainda diz que "a `api` hoje só recusa valor ausente ou vazio", o que ficou desatualizado. Desde `b286b35` o código valida o mínimo de 32 bytes e a diferença.

## Observações novas (não bloqueiam a R2)

1. **O commit `b286b35` inclui conteúdo que não está em `resultado-r2.md`:** `apps/api/Dockerfile` (+57), `apps/api/.dockerignore` (+8) e, em `.env.example`, `WORKER_ADDRESS_SPACE_BYTES` com o comentário sobre `RLIMIT_DATA`, que vem do worker e da T-028. O commit leva só `Refs: T-037`. Não revisei esse conteúdo nesta reavaliação. Isso fica com o coordenador: atribuir à tarefa certa (provavelmente T-033 ou T-028) e garantir que tenha revisor próprio.
2. **`test_api_csrf_r2.py` não está em `casos_aprovados`.** O hash atual é `4215a39a438125aee079c7167aa5df3f448c772eb0933b0e14a74ca86b13b5ea`. Se for para congelá-lo como os outros casos da T-037, o registro é do coordenador.
3. **A evidência do frontmatter (`evidencias/T-037/pytest.txt`) ainda aponta para a primeira rodada.** A prova da R2 está em `pytest-r2.txt` (219 passed, segundo o executor), e atualizar a referência cabe ao coordenador.

## O que falta

- Rodar de novo `test_api_chat_review_r5.py::test_R3_drain_beyond_deadline_logs_and_N5_clears_loop` e `::test_R4_cancelled_turn_uses_timestamp_instant_not_iso_sort` (ou a suíte inteira) num ambiente sem disputa de Docker, guardando a saída completa. Até lá, a prova desta reavaliação fica como **Falhou**, com causa não confirmada, e não como `Passou`.
- As pendências menores do arquiteto e do deploy listadas acima, e as observações 1 a 3, ficam com o coordenador.
