# Relatório da T-041 — Langfuse saudável e provisionado na pilha de produção (`DEP-OBS-001`)

- **Data (UTC)**: 2026-12-02
- **Papel**: `avaliacao-observabilidade` (provedor `google`; revisor `openai`)
- **Dispatch Orca**: `ctx_e84ed0eedc5c`
- **Requisito**: `DEP-OBS-001` (subida saudável dentro dos limites de memória da topologia e provisionamento declarativo de organização, projeto, chaves e usuário)
- **Status**: `Passou` (parte de infraestrutura e provisionamento declarativo do perfil `langfuse`; exportação de traces de `api`/`worker` pertence à T-040)

---

## 1. Resumo das alterações

| Arquivo | Mudança |
| --- | --- |
| `infra/compose.prod.yaml` | `langfuse-web`: `mem_limit` de `1g` → `3g` e `NODE_OPTIONS=--max-old-space-size=2048`; `langfuse-worker`: `mem_limit` de `1g` → `2g` e `NODE_OPTIONS=--max-old-space-size=1536`. |
| `infra/compose.langfuse.yaml` | Adicionadas as 9 variáveis de inicialização headless em `langfuse-web` com `${VAR:?}`: `LANGFUSE_INIT_ORG_ID`, `LANGFUSE_INIT_ORG_NAME`, `LANGFUSE_INIT_PROJECT_ID`, `LANGFUSE_INIT_PROJECT_NAME`, `LANGFUSE_INIT_PROJECT_PUBLIC_KEY` (← `LANGFUSE_PUBLIC_KEY`), `LANGFUSE_INIT_PROJECT_SECRET_KEY` (← `LANGFUSE_SECRET_KEY`), `LANGFUSE_INIT_USER_EMAIL`, `LANGFUSE_INIT_USER_NAME`, `LANGFUSE_INIT_USER_PASSWORD`. |
| `.env.production.example` | Documentadas todas as variáveis `LANGFUSE_INIT_*` (com `LANGFUSE_INIT_USER_PASSWORD=` vazia, sem segredo real). |
| `docs/operacao/deploy.md` | Atualizadas a tabela de variáveis (§3.2) e a seção §4.5 (provisionamento declarativo, limites de memória, `NODE_OPTIONS` e revisão da soma de memória na VM de 32 GiB). |
| `infra/tests/test_dep_obs_langfuse.py` | Novo arquivo de casos de teste para `DEP-OBS-001` (G3 por delegação; atualizado em R3 e R4 para atender às revisões OpenAI e Anthropic; SHA-256 final `641acfa27c1352bd50d6d31dce1374b184800338d5877373b7c8f3bca87ea7af`). |
| `infra/tests/conftest.py` | Autorizado pelo coordenador (`msg_75627eb698c1`): acrescentados apenas campos sintéticos `LANGFUSE_INIT_*` em `sample_prod_env()`, sem alterar asserções; diff e SHA-256 registrados em `alteracao-conftest.txt`. |

Nenhuma alteração em `apps/`, `packages/` ou frontmatter de tarefas.

---

## 2. Base técnica e decisão de memória / `NODE_OPTIONS`

- **Problema observado antes (T-021)**: com `mem_limit: 1g` e sem `NODE_OPTIONS`, o Node.js/V8 limitava o heap a ~503 MB; `langfuse-web` (imagem `4.81.0`) atingiu V8 heap OOM em ~9 s (`RestartCount=2`) e já consumia `726.3 MiB` ocioso.
- **Documentação oficial do Langfuse self-hosted**:
  - Recomenda configurar `NODE_OPTIONS=--max-old-space-size=<MiB>` em `langfuse-web` e `langfuse-worker` para alinhar o heap V8 ao limite do contêiner (abaixo do `mem_limit` para que o GC atue antes do OOM killer do kernel).
  - Recomenda para **alto volume em produção**: `langfuse-web` 4 GiB, `langfuse-worker` 4 GiB, `clickhouse` 8 GiB, `langfuse-postgres` 4 GiB, `redis` 1,5–2 GiB (total ~`22,5 GiB` só para o Langfuse).
  - Para inicialização headless (`LANGFUSE_INIT_*`), `LANGFUSE_INIT_ORG_ID` é a âncora obrigatória; o provisionamento é idempotente em reinicializações posteriores.
- **Dimensionamento adotado para a topologia da ADR-0019 (volume baixo previsto, VM única de 32 GiB)**:
  - `langfuse-web`: `mem_limit: 3g` (`3072 MiB`), `NODE_OPTIONS=--max-old-space-size=2048` (~67% do cgroup, 1 GiB de headroom para memória nativa/Next.js/buffers).
  - `langfuse-worker`: `mem_limit: 2g` (`2048 MiB`), `NODE_OPTIONS=--max-old-space-size=1536` (75% do cgroup, 512 MiB de headroom nativo).
  - Demais serviços mantidos: `clickhouse: 4g`, `langfuse-postgres: 1g`, `minio: 512m`, `redis: 512m`.

---

## 3. Revisão da soma de memória da ADR-0019

| Grupo / Serviço | `mem_limit` (`compose.prod.yaml`) | Pico medido na prova | % do limite |
| --- | --- | --- | --- |
| **Pilha básica contínua (6 serviços)** | | *(medição T-035 R1–R4)* | |
| `api` | `4 GiB` | `2.35 GiB` | `58.75%` |
| `worker` | `5 GiB` | `785.1 MiB` | `15.33%` |
| `app-postgres` | `2 GiB` | `70.37 MiB` | `3.44%` |
| `qdrant` | `2 GiB` | `254.9 MiB` | `12.45%` |
| `web` | `512 MiB` | `107.5 MiB` | `20.99%` |
| `caddy` | `256 MiB` | `53.14 MiB` | `20.76%` |
| **Subtotal pilha básica contínua** | **`13.75 GiB`** | *(~`3.67 GiB` pior caso composto)* | — |
| **Perfil `langfuse` (6 serviços)** | | *(medição T-041 R1 / R2)* | |
| `langfuse-web` (`--max-old-space-size=2048`) | `3 GiB` | `1.252 GiB` (R1) / `1.215 GiB` (R2) | `41.74%` / `40.48%` |
| `langfuse-worker` (`--max-old-space-size=1536`) | `2 GiB` | `483.5 MiB` (R1) / `464.8 MiB` (R2) | `23.61%` / `22.69%` |
| `clickhouse` | `4 GiB` | `673.2 MiB` (R1) / `268.2 MiB` (R2) | `16.43%` / `6.55%` |
| `langfuse-postgres` | `1 GiB` | `78.89 MiB` (R1) / `74.05 MiB` (R2) | `7.70%` / `7.23%` |
| `minio` | `512 MiB` | `102.3 MiB` (R1) / `63.66 MiB` (R2) | `19.98%` / `12.43%` |
| `redis` | `512 MiB` | `9.977 MiB` (R1) / `8.387 MiB` (R2) | `1.95%` / `1.64%` |
| **Subtotal perfil `langfuse`** | **`11.00 GiB`** | **`2.57 GiB` (R1) / `2.07 GiB` (R2)** | — |
| **Total contínuo (12 serviços)** | **`24.75 GiB`** | **~`6.24 GiB` (picos combinados)** | — |

### Veredito de capacidade da VM planejada na ADR-0019

- **Com o dimensionamento ajustado para baixo volume (`24.75 GiB` de limites contínuos)**: a VM planejada de **32 GiB** na ADR-0019 **comporta** a pilha básica + perfil `langfuse` com **`7.25 GiB`** de folga para SO, Docker daemon e cache de páginas do Postgres/ClickHouse, mantendo todos os 12 serviços muito abaixo do gatilho de 85% (maior pico no perfil `langfuse`: `langfuse-web` em `41.74%` durante inicialização/migrações).
- **Ressalva para alto volume**: se o volume de traces crescer a ponto de exigir o dimensionamento oficial completo de produção do Langfuse (`4 GiB` web + `4 GiB` worker + `8 GiB` ClickHouse + `4 GiB` Postgres + `2 GiB` Redis + `0.5 GiB` MinIO = `22.50 GiB`), a soma dos limites contínuos subiria para **`36.25 GiB`**, o que **não** caberia na VM de 32 GiB e exigiria escalar a VM para **48 GiB ou 64 GiB** (ou isolar o Langfuse em VM dedicada), seguindo o critério medido da ADR-0019 §5.

---

## 4. Execuções e evidências

| Etapa | Resultado | Arquivo de evidência | Observação |
| --- | --- | --- | --- |
| G3 (casos antes da implementação) | `Falhou` (esperado: 2 falhas) | `g3-falhando.txt` | Falhou por ausência de `${LANGFUSE_INIT_ORG_ID:?}` no overlay e `langfuse-web mem_limit` de `1024 MiB < 2048 MiB`. |
| Alteração autorizada em `conftest.py` | Registrada | `alteracao-conftest.txt` | SHA-256 antigo `4a4a44c2...1d72` → novo `5c2f28e1...a58e` (`msg_75627eb698c1`). |
| Prova focal R1 (`test_dep_obs_langfuse.py` + estáticos T-033) | `Falhou` (28 passaram, 1 falhou) | `pytest-focal-r1.txt`, `docker-stats-langfuse-r1.jsonl` | Todos os 26 testes estáticos de T-033 e os 2 estáticos de T-041 passaram; `up -d --wait` subiu os 6 serviços saudáveis com `RestartCount=0` e `OOMKilled=false` (`langfuse-web` pico `1.252 GiB / 3 GiB`). A única falha foi defeito da sonda no teste novo (`127.0.0.1:3000` em vez de `$HOSTNAME:3000`, pois `langfuse-web` escuta em `$HOSTNAME`, igual ao healthcheck oficial). Falha preservada em R1; **sanitizada em R3** trocando o valor efêmero reversível em `LF_AUTH_B64=` (linha 172) por `[REDACTED]`, mantendo a falha e o resto da saída intactos. |
| Prova focal R2 (`test_dep_obs_langfuse.py` após ajuste de `$HOSTNAME`) | `Passou` (3/3 em `39.07 s`) | `pytest-focal-r2.txt`, `docker-stats-langfuse.jsonl` | Todos os 6 serviços `running`/`healthy`/`RestartCount=0`/`OOMKilled=false`; `GET http://$HOSTNAME:3000/api/public/projects` autenticada com `LANGFUSE_PUBLIC_KEY:LANGFUSE_SECRET_KEY` retornou HTTP 200 com o projeto provisionado (`id` e `name`); `langfuse-postgres` confirmou organização e usuário inicial; `0` contêineres, volumes ou redes remanescentes após teardown. |
| Prova focal R3 (correção dos achados R1 e R2 da revisão OpenAI) | `Passou` na pilha real (3/4 na R3 completa; 3/3 unitários em R3-unit) | `pytest-focal-r3.txt`, `pytest-focal-r3-unit.txt`, `alteracao-teste-r3.txt` | **R1 (confidencialidade e harness)**: `pytest-focal-r1.txt` sanitizado (`LF_AUTH_B64=[REDACTED]`); harness corrigido com `_sanitize_diagnostic(...)`, extração de `returncode` para evitar `repr(CompletedProcess)` com segredos e leitura das credenciais dentro do contêiner `langfuse-web` (zero `-e` em `docker compose exec`); `docker compose logs --no-color` dos 6 serviços + saída de `up -d --wait` auditados contra todos os 12 canários (10 segredos/chaves + `pk:sk` + `base64(pk:sk)`) com 0 vazamentos. **R2 (usuário admin e senha)**: login real via NextAuth (`/api/auth/csrf` → `/api/auth/callback/credentials` → `/api/auth/session`) passou com a senha provisionada, rejeitou senha incorreta sem emitir cookie de sessão, confirmou papel `OWNER` na organização e no projeto na sessão autenticada e confirmou `OWNER` + presença de hash de senha no `langfuse-postgres` (sem imprimir senha/hash). Na R3 completa (`50.12 s`), o teste de pilha real e os 2 testes de configuração/memória passaram; a única falha foi a checagem auto-referencial no teste unitário novo de sanitização, corrigida imediatamente para inspecionar apenas a função de pilha (`pytest-focal-r3-unit.txt`: `3 passed in 1.32 s`, sem alterar a função de pilha já aprovada em R3). `0` contêineres, volumes ou redes remanescentes. |
| Prova focal R4 (ressalva P3 A1 e rastreabilidade A2 da reavaliação Anthropic) | `Passou` (`5/5` em `40.70 s` com o hash final) | `pytest-focal-r4.txt`, `alteracao-teste-r4.txt` | Substituídos os `assert` cuja introspecção do pytest poderia imprimir o canário ou a saída crua (`:186`, `:193` e laço de logs `:551-554`) por `_assert_no_canary_leak(...)` / `pytest.fail(..., pytrace=False)`, verificando os logs por serviço e nomeando apenas o canário e o serviço (sem valor nem saída); nenhuma asserção removida. Adicionado `test_falha_de_canario_nao_expoe_valor_nem_saida_bruta` simulando vazamento (`canario_7` em `langfuse-web`) e confirmando ausência do valor e da saída bruta na mensagem de falha. Rodada focal única executada com o SHA-256 final `641acfa27c1352bd50d6d31dce1374b184800338d5877373b7c8f3bca87ea7af`: `5 passed in 40.70 s`, `0` recursos remanescentes. |

### Hashes SHA-256 relevantes

- `infra/tests/test_dep_obs_langfuse.py`: `641acfa27c1352bd50d6d31dce1374b184800338d5877373b7c8f3bca87ea7af` (anterior R3: `c1a8c3d659018384cb8ea6978ff77e0b1c507c6bd50505ad3b783a6c5b6cf4f8`; anterior R2: `649cc7937c94127c3cfd8c73cf173c0b159e78c7ab72d7042a86eaf06de4038a`)
- `infra/tests/conftest.py`: `5c2f28e1f6218cd10781c7e8ad8f23d1fb361784cd6d2fe5782c11ad8683a58e` (antigo: `4a4a44c2e6fe0dd7b7165130d974b0a22708407af6f8926d0ddd882417151d72`)
