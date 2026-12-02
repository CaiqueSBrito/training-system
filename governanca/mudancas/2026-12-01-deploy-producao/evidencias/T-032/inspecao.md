# T-032 — inspeção das ADRs 0019 e 0020 e do design contra DEP-TOP-001, DEP-PRX-001 e DEP-BD-001

Autor: `arquiteto` (anthropic), 2026-12-01. Inspeção do próprio autor; a revisão independente é da google (T-032, campo Revisão). Não substitui revisão nem G4. G1/G2 por delegação do humano (`progresso.md`, 2026-12-01).

Arquivos inspecionados: `docs/adr/0019-topologia-producao.md`, `docs/adr/0020-papeis-banco.md`, `governanca/mudancas/2026-12-01-deploy-producao/design.md`.

> **Revisão R2 (2026-12-02)**: a revisão google reprovou a R1. As correções da matriz do DEP-BD-001 (UPDATE em `document_version`, `chunk` e `chat_continuation`; `chat_rate_event` e `document_request_content` reduzidos) e do backup estão em `correcoes-r2.md`, com a sonda sobre o esquema real em `sonda-privilegios-pg17-r2.txt`. As linhas do DEP-BD-001 abaixo valem com a matriz R2.

Escopo do status: "Passou (inspeção)" diz que a decisão escrita cobre o requisito e o cenário. O comportamento em execução (pilha subindo, Caddy, papéis no banco) é da T-033 e da T-035 e fica **Não executado** nesta tarefa. A sonda `sonda-privilegios-pg17.txt` é execução real, mas só das premissas do Postgres em que a ADR-0020 se apoia.

## Itens pedidos pelo despacho

| Item pedido | Onde | Status |
| --- | --- | --- |
| VM Linux única x86-64, região no Brasil, Docker Compose | ADR-0019 §1, §2 | Passou (inspeção) |
| Caddy na borda: HTTPS, redireciona HTTP, `/api/*` → api com `flush_interval -1` e timeouts acima do prazo do turno; resto → web Next standalone | ADR-0019 §3; design §6 | Passou (inspeção) |
| Serviços web, api, worker, migrate (one-shot, antes de api/worker), app-postgres, qdrant | ADR-0019 §2 (tabela, ordem); design §3, §8 | Passou (inspeção) |
| Langfuse em perfil opcional | ADR-0019 §4; design §3 (perfil `langfuse`) | Passou (inspeção) |
| Volumes | ADR-0019 §2; design §3 | Passou (inspeção) |
| Limites de memória por serviço | ADR-0019 §2 (tabela; soma ≈ 13,8 GiB); design §3 | Passou (inspeção); valores a confirmar pela medição da T-035 |
| Dimensionamento mínimo 8 vCPU, 16 GiB, 100 GiB SSD | ADR-0019 §1 (32 GiB com Langfuse) | Passou (inspeção) |
| Critério medido para sair da VM única | ADR-0019 §5 (seis gatilhos medidos em 7 dias) | Passou (inspeção) |
| Alternativas Kubernetes, PaaS, serverless, Nginx com motivo | ADR-0019, Alternativas (mais Traefik, proxy pela web, várias VMs) | Passou (inspeção) |
| Papel de migração dono do esquema; papel de execução sem DDL, sem ALTER/DISABLE TRIGGER, sem TRUNCATE, só DML necessário, EXECUTE só nas funções da Procrastinate usadas | ADR-0020 §1, §2, §3 | Passou (inspeção) |
| Como os grants são aplicados pelo serviço migrate | ADR-0020 §4; design §5 (`migrar.py`: Alembic → grants → verificação) | Passou (inspeção) |
| Impacto nos testes (hoje um papel só) | ADR-0020 §5 | Passou (inspeção) |
| design.md: nomes de serviços, imagens, variáveis por serviço sem valores, papéis, portas internas, healthchecks, ordem, limites, backup/restauração, interface para T-033/T-034/T-035 | design §1–§11 | Passou (inspeção) |
| Índice `docs/README.md` e §11 da arquitetura | `docs/README.md` (linhas 0019, 0020); `docs/arquitetura/pipeline-rag.md` §11 item 12 | Passou (inspeção) |

## Requisitos da tarefa

| Requisito / cenário | Como a decisão cumpre | Status |
| --- | --- | --- |
| DEP-TOP-001: migração única num serviço próprio antes de `api` e `worker` | ADR-0019 §2: só o `migrate` migra; `api`/`worker` com `depends_on: service_completed_successfully`; as apps continuam sem migrar (READMEs). Design §3, §8 | Passou (inspeção) |
| DEP-TOP-001: cada serviço pronto só depois do healthcheck | ADR-0019 §2; design §7 (teste por serviço) e §8 (`up -d --wait`, `service_healthy`) | Passou (inspeção) |
| DEP-TOP-001, cenário 1: banco vazio → cabeça do Alembic é a última e api/worker só depois | design §5 passo (1) e (3) do `migrar.py` (confere cabeça igual à do código) e §8 passo 2 | Passou (inspeção); execução Não executado (T-033) |
| DEP-TOP-001, cenário 2: migração falha → api/worker não iniciam | ADR-0019 §2; design §8 (dependência de conclusão com sucesso); ADR-0020 §4 (falha de grant/verificação também é falha do `migrate`) | Passou (inspeção); execução Não executado (T-033) |
| DEP-PRX-001: só HTTPS, HTTP redireciona | ADR-0019 §3; design §6 (site com nome, redirecionamento automático, HSTS; `tls internal` na prova local) | Passou (inspeção); execução Não executado (T-033/T-035) |
| DEP-PRX-001: `/api/*` → api sem buffer | ADR-0019 §3 (`flush_interval -1`, sem `encode`); design §6 | Passou (inspeção) |
| DEP-PRX-001: nenhum timeout menor que o prazo do turno | ADR-0019 §3 (todos ≥ `T + 120 s`); design §6 (`read_timeout`/`write_timeout` 300 s; `write` do servidor 0; `response_header_timeout` 60 s, e a API envia os cabeçalhos do SSE antes do trabalho do turno) | Passou (inspeção) |
| DEP-PRX-001: demais rotas → web | ADR-0019 §3; design §6 (`handle` → `web:3000`) | Passou (inspeção) |
| DEP-PRX-001, cenário 1: progresso chega antes do final | depende do item acima; prova pelo Caddy na T-035 | Não executado (T-035) |
| DEP-BD-001: api/worker com papel de execução sem DDL nem desligar gatilhos | ADR-0020 §1 (não é dono de nada), §2 (sem `TRUNCATE`/`TRIGGER`/`REFERENCES`/`CREATE`/`TEMPORARY`), §4 (verificação no `migrate`); design §4, §5 (variáveis por serviço) | Passou (inspeção) |
| DEP-BD-001: migrações com papel de migração distinto | ADR-0020 §1, §4; design §4 (`migrate` recebe só as credenciais de migração) | Passou (inspeção) |
| DEP-BD-001, cenário 1: `ALTER TABLE document_request DISABLE TRIGGER ALL` e `DROP TABLE` recusados | premissa provada em Postgres 17.11 descartável: `42501 must be owner of table document_request` para os dois; também `TRUNCATE`, `CREATE TABLE`, `CREATE TEMP TABLE`, `SET session_replication_role`, `CREATE TRIGGER` e `EXECUTE` fora da lista recusados com `42501` (`sonda-privilegios-pg17.txt`) | Passou (sonda das premissas); com a pilha e a matriz definitiva Não executado (T-033) |
| DEP-BD-001, cenário 2: jornada completa sem recusa legítima | ADR-0020 §2 (matriz inicial) e §5 (prova com a jornada); a sonda mostra que gatilhos disparam e as funções da Procrastinate rodam com direitos de quem chama sem `EXECUTE` nas funções de gatilho (`defer_jobs_v2` gravou evento por gatilho; `has_function_privilege` = f) e que o esquema vendorizado aplica com dono não superusuário | Passou (sonda das premissas, R1); R2: matriz aplicada ao esquema real (0008, 33 tabelas) e instruções de bloqueio e upsert do código executadas como papel de execução, `sonda-privilegios-pg17-r2.txt`; jornada Não executado (T-033/T-035) |

## Conferências de coerência

| Conferência | Resultado |
| --- | --- |
| ADR-0019 × ADR-0011 item 4 (proxy sem buffer, timeout acima do turno) | coerente; a ADR-0019 troca o exemplo "nginx" pelo Caddy sem editar a 0011 |
| ADR-0019 × ADR-0017 (cookie `__Host-`, `Secure`, mesma origem; proxies confiáveis) | coerente: uma origem com `/api` removido no Caddy; `--forwarded-allow-ips` só com o IP fixo do `caddy` |
| ADR-0019 × ADR-0010 (um deploy, um banco) e ADR-0012 (fila no Postgres, critério de revisão) | coerente; o critério da 0012 entra como um dos gatilhos da ADR-0019 §5 |
| ADR-0019 × ADR-0005/0008 (Langfuse separado e opcional) | coerente: perfil `langfuse`, rede própria, sem porta pública |
| ADR-0019 × ADR-0007 (carência de 7 dias) | coerente: imagens base e Caddy fixadas por tag e digest com a carência |
| ADR-0020 × achado S8 da T-028 | responde ao que é do banco (DDL, gatilhos, `TRUNCATE`); a ADR registra que enfileirar tarefas registradas e escrever dados de qualquer dono continuam possíveis a um processo comprometido |
| Limites de memória: soma dos contínuos ≤ RAM menos folga | 0,25 + 0,5 + 4 + 5 + 2 + 2 = 13,75 GiB em 16 GiB |
| `WORKER_MEMORY_BYTES` (4 GiB) < `mem_limit` do `worker` (5 GiB) | coerente; T-033 confere |
| Nenhuma mudança de código das apps | as apps leem ambiente por cima do `.env` (conferido em `training_lineage.config`, `training_llm.read_settings`, `ApiSettings.from_env`, `WorkerSettings.from_env`); única mudança fora de `infra/`: `output: "standalone"` da `apps/web`, do papel `frontend` (registrado na ADR-0019 e no design §1) |

## Pendências e limites conhecidos

- A matriz de grants do ADR-0020 §2 é inicial, derivada de inspeção do código e das migrações; a definitiva sai da T-033 com a prova da jornada.
- A API não tem rota de saúde que prove a composição do chat; o healthcheck por `/openapi.json` é limitação registrada na ADR-0019.
- `output: "standalone"` em `apps/web/next.config.ts` precisa ser pedido ao papel `frontend` antes da imagem da `web`.
- Nenhum arquivo de código, infraestrutura ou frontmatter foi editado; sem commit.
