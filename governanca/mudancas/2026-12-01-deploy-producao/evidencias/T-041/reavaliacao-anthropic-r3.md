# Reavaliação Anthropic — T-041 (R3)

Data: 2026-12-03. Autor: google; revisor original: openai (`revisao-openai.md`); esta reavaliação, somente leitura, é da anthropic e substitui a do revisor openai, que estava indisponível (dispatch `ctx_dd8ffb137609`). Snapshot: `8956ca5d79e9d533075fb95d36d3a5fd213a4c70` (HEAD).

**Veredito: aprovada com uma ressalva P3, que não bloqueia.** Os dois achados da revisão openai (R1 sobre logs e credencial no diagnóstico; R2 sobre senha e papel) foram corrigidos no teste e nas evidências. Ainda resta um caminho de falha em que o pytest imprimiria o canário vazado (ressalva A1). Esta reavaliação não é o aceite G4, que é do humano, nem a conclusão integral de DEP-OBS-001: a exportação de traces de `api`/`worker` pertence à T-040.

## Conferência dos achados da revisão openai

| Item | Status | Evidência |
| --- | --- | --- |
| Nenhuma credencial real nas evidências | Passou | Busquei `pk-lf-…`, `sk-lf-…`, `LF_AUTH_B64=`, `Basic <b64>`, os prefixos base64 de `pk-lf-`/`sk-lf-` (`cGstbGYt`, `c2stbGYt`) e cadeias base64 com 40 caracteres ou mais em `evidencias/T-041/`. Os únicos resultados são: `LF_AUTH_B64=[REDACTED]` (`pytest-focal-r1.txt:172`); trechos de código-fonte (`{auth_b64}`, `{pair_b64}`); os canários falsos `pk-lf-canary1234567890` e `sk-lf-canary9876543210` do teste unitário (`pytest-focal-r3.txt:19-20`, `alteracao-teste-r3.txt:97-98`); e hashes SHA-256 de arquivos. Nenhum desses valores é credencial. |
| Evidência R1 sanitizada, com a falha preservada | Passou | `pytest-focal-r1.txt:172` mantém o `CompletedProcess` com `ECONNREFUSED 127.0.0.1:3000` e o resultado 28/29. Só o valor de `LF_AUTH_B64` foi trocado. A sanitização está documentada em `relatorio.md` §4. O valor antigo continua no commit `43ba738`, como a tarefa já registra: era um par efêmero de uma pilha destruída. |
| Credencial fora dos argumentos de subprocesso | Passou | As sondas `node -e` (`test_dep_obs_langfuse.py`, passos 2 e 3) leem `LANGFUSE_INIT_PROJECT_*_KEY`, `LANGFUSE_INIT_USER_EMAIL` e `LANGFUSE_INIT_USER_PASSWORD` de `process.env` dentro de `langfuse-web`. Não há `exec -T -e`. O psql recebe só o usuário do banco e um SQL sem segredo. Um `TimeoutExpired` mostraria o `cmd`, e o `cmd` já não carrega credencial. |
| Diagnósticos sem `repr(CompletedProcess)` e sanitizados | Passou, com ressalva A1 | Toda asserção sobre o código de saída compara um `int` (`up_rc`, `api_rc`, `login_rc`, `pg_rc` etc.). A mensagem passa por `_sanitize_diagnostic(...)` com os 12 canários (valor bruto e base64) e regex para `Authorization`, `Basic`/`Bearer`, `pk/sk-lf-` e `password=`. O teste unitário dedicado passou (`pytest-focal-r3-unit.txt`: 3 passed em 1,32 s) e verifica, via `inspect.getsource`, que a função de pilha não usa `-e` nem `LF_AUTH_B64`. |
| Varredura de logs dos 6 serviços | Passou | Passo 5 do teste de pilha: `docker compose logs --no-color` de `langfuse-postgres`, `clickhouse`, `redis`, `minio`, `langfuse-worker` e `langfuse-web`. O stdout e o stderr de `up -d --wait` entram na mesma busca. O teste exige logs não vazios e confere os 12 canários: as 10 variáveis secretas, o par `pk:sk` e o base64 do par. Em `pytest-focal-r3.txt`, o teste de pilha passou (3 passed, 1 failed, em 50,12 s). |
| Login com a senha provisionada | Passou | A sonda percorre o NextAuth real (`/api/auth/csrf` → `/api/auth/callback/credentials` → `/api/auth/session`). Ela exige um cookie `next-auth.session-token` e uma sessão com o `email` provisionado. |
| Recusa de senha errada | Passou | `tryLogin(goodPass + "-wrong")` precisa terminar com `ok=false` e `hasSessionCookie=false`. O processo só sai com 0 quando `good.ok && !bad.ok`. |
| Papel OWNER | Passou | A sessão autenticada precisa listar a organização e o projeto com papel `OWNER`/`ADMIN`. O SQL exige exatamente `org|nome|email|OWNER|t`, em que `t` indica um hash de senha não nulo com mais de 20 caracteres. O hash não é selecionado nem impresso. |
| Limites de memória | Passou | `compose.prod.yaml`: `langfuse-web` com `mem_limit: 3g` e `NODE_OPTIONS=--max-old-space-size=2048`; `langfuse-worker` com `2g` e `1536`. Os demais ficam como antes (ClickHouse 4g, Postgres 1g, MinIO e Redis 512m). A soma contínua é 24,75 GiB, abaixo do limite de 28 GiB do teste e dos 32 GiB da ADR-0019. Nenhum serviço do perfil publica `ports`, e a rede `observability` é `internal: true`. |
| Saúde sem reinício | Passou (por evidência) | O passo 1 do teste exige `running`, `healthy`, `RestartCount == 0` e `OOMKilled is False` nos 6 serviços, e o teste de pilha passou na R3. Os picos estão em `docker-stats-langfuse*.jsonl` (web ≈ 41,7 % do limite), já recalculados pela revisão openai. |
| Provisionamento declarativo obrigatório | Passou | `compose.langfuse.yaml` traz as 9 variáveis `LANGFUSE_INIT_*` com `${VAR:?}` em `langfuse-web`. A chave pública e a secreta são as mesmas que `api`/`worker` usam. |
| Hashes dos casos | Passou | `test_dep_obs_langfuse.py` `c1a8c3d6…f8f8` e `conftest.py` `5c2f28e1…a58e` conferem com a tarefa, o relatório e `alteracao-*.txt`. O teste está commitado em `8956ca5`, e a árvore de `infra/` está limpa. |
| Governança | Passou | `uv run validar-governanca`: 10 mudanças, 41 tarefas, 65 requisitos. |
| Reexecução com containers | Não executado | Fora do escopo deste despacho. A avaliação operacional se baseia nos artefatos existentes. |

## Ressalvas

### A1 — P3 — Uma falha de canário ainda imprimiria o segredo pela introspecção do pytest

Referências: `infra/tests/test_dep_obs_langfuse.py:551-554` (laço de canários dos logs) e `:193` (`assert env[secret_var] not in combined`).

A mensagem personalizada só nomeia a variável. Mesmo assim, a reescrita de asserções do pytest está ativa (o `pyproject.toml` não tem `--assert=plain`) e acrescenta a explicação `assert '<valor>' not in '<texto>'`, junto com o trecho em que o valor aparece. Reproduzi isso sem containers, com um teste descartável fora do repositório: um canário falso `sk-lf-FAKECANARY…` apareceu integralmente na linha `E   assert 'sk-lf-FAKE…' not in …` e no bloco "is contained here". A explicação de `assert missing in combined` (`:186`) também imprime a saída do compose sem sanitização; os erros de variável ausente do compose não trazem valores, então o risco é baixo.

Impacto: só se manifesta no caminho em que o vazamento já aconteceu. No teste de pilha, os canários são aleatórios por execução e a pilha é destruída. Ainda assim, uma falha registrada como evidência repetiria a classe do achado R1 original, e a revisão openai pediu explicitamente "sem imprimir os canários ao falhar". Correção sugerida, que exige autorização para alterar o caso congelado: trocar a asserção por `if secret_val in all_runtime_output: pytest.fail(f"Vazamento de {secret_name} …", pytrace=False)`, e fazer o mesmo em `:193`. Para `:186`, basta um `if … : pytest.fail(_sanitize_diagnostic(...))`.

### A2 — Observação — Vínculo entre a R3 completa e o hash final

`pytest-focal-r3.txt` rodou com uma versão intermediária do teste unitário (`Path(__file__).read_text`). O arquivo final usa `inspect.getsource` (`pytest-focal-r3-unit.txt`). O relatório afirma que a função de pilha não mudou entre as duas versões. Não consegui comprovar isso byte a byte pelos artefatos, porque não há o SHA-256 do arquivo no momento da R3 completa. Nada no diff (`alteracao-teste-r3.txt`) indica mudança na função de pilha depois da R3. Se o humano quiser rastreabilidade total, uma nova rodada focal com o hash `c1a8c3d6…` fecha a lacuna.

## Escopo desta reavaliação

Li `AGENTS.md`, `delta.md` (DEP-OBS-001), `tarefas/T-041.md`, todos os artefatos de `evidencias/T-041/`, `infra/tests/test_dep_obs_langfuse.py`, `infra/tests/conftest.py` (`run_compose`), `infra/compose.prod.yaml` e `infra/compose.langfuse.yaml`. Não subi containers. Nenhum arquivo do repositório foi alterado além deste parecer.
