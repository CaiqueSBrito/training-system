# ADR-0019 — Topologia de produção: VM única no Brasil com Docker Compose e Caddy na borda

Estado: **Aceita** (por delegação do humano, 2026-12-01: "Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma"; registro em `governanca/progresso/progresso.md`). G1 da mudança `2026-12-01-deploy-producao`. Requisitos: DEP-TOP-001, DEP-PRX-001.

## Contexto

A aplicação roda só em desenvolvimento: `uv run` para a `apps/api` e a `apps/worker`, `npm run dev` para a `apps/web`, e `infra/compose.yaml` sobe Qdrant, o Postgres da aplicação e o Langfuse para testes, com portas no `127.0.0.1` do host. Para ir a produção falta decidir onde e como as peças rodam.

Restrições que já estão decididas:

- **Um deploy e um banco da aplicação** (ADR-0010): `api` e `worker` são processos da mesma base de código sobre o mesmo Postgres, que guarda linhagem, contas, sessões e fila (ADR-0008, ADR-0012, ADR-0017). Sem microserviços.
- **SSE no chat** (ADR-0011, item 4): qualquer proxy na frente da API fica sem buffer e com timeout de leitura acima da duração de um turno. O turno tem prazo de `API_CHAT_TURN_TIMEOUT_SECONDS` (180 s por padrão) e, depois dele, a drenagem do domínio pode demorar mais (README da `apps/api`, R5).
- **Cookie `__Host-training_session`** (ADR-0017): `Secure`, `Path=/`, sem `Domain`. Exige HTTPS e que web e API estejam na **mesma origem**; `API_COOKIE_SECURE=false` é recusado.
- **Proxies confiáveis**: a API não interpreta cabeçalhos encaminhados por conta própria; o Uvicorn precisa de `--proxy-headers --forwarded-allow-ips` apontando só para o proxy (README da `apps/api`). O limite de tentativas usa o endereço de origem, então um proxy mal declarado coloca todos os usuários na mesma origem.
- **Modelos pesados em processo**: o reranker `bge-reranker-v2-m3` roda na API (ADR-0003) e o Docling/torch roda no worker (ADR-0009). Os limites de concorrência do chat valem por processo (`API_CHAT_MAX_ACTIVE_*`).
- **Langfuse desligado hoje** (progresso, 2026-11-25) e opcional para o chat funcionar (ADR-0005, Consequências): a exportação é assíncrona e a linhagem não depende dele.
- **Dados de usuários brasileiros** (LGPD): os documentos enviados, as contas e a linhagem ficam em território nacional. As chamadas aos provedores de LLM saem do país e dependem de cláusulas-padrão da ANPD (Resolução CD/ANPD nº 19/2024), exigência registrada no runbook e fora desta ADR.
- **Operação por uma pessoa**: um desenvolvedor humano opera; volume baixo previsto (ADR-0012, item 5).

## Decisão

### 1. Uma VM Linux x86-64 numa região no Brasil

- Uma única VM Linux **x86-64** (as imagens de torch e os pesos são construídos para essa arquitetura) num provedor com região em **São Paulo**. O código e as imagens ficam neutros de provedor; o runbook dá exemplos sem prender a nenhum.
- **Dimensionamento mínimo**: **8 vCPU, 16 GiB de RAM, 100 GiB de SSD**, sem o perfil Langfuse. Com o perfil `langfuse` ligado, **32 GiB de RAM** (ClickHouse, Redis, MinIO e o Postgres do Langfuse somam vários GiB).
- Docker Engine com o plugin Compose v2; nada da aplicação instalado no host além disso.

### 2. Docker Compose como orquestrador

Um arquivo de produção (`infra/compose.prod.yaml`, separado do `infra/compose.yaml` de desenvolvimento) com estes serviços:

| Serviço | O quê | Rede/porta interna | Publica no host |
| --- | --- | --- | --- |
| `caddy` | proxy de borda, TLS | 80, 443 | **sim**: 80/tcp e 443/tcp (só ele) |
| `web` | Next.js em modo `standalone` (`node server.js`) | 3000 | não |
| `api` | Uvicorn com `training_api.app:app_from_env --factory`, **um processo** | 8000 | não |
| `worker` | `training-worker` (Procrastinate) | — | não |
| `migrate` | execução única: Alembic até `head` e grants (ADR-0020); termina com código 0 ou falha | — | não |
| `app-postgres` | Postgres 17 da aplicação | 5432 | não |
| `qdrant` | Qdrant | 6333 | não |
| perfil `langfuse` | os serviços do Langfuse da `infra/compose.yaml` | internos | não |

- **Ordem de subida** (DEP-TOP-001): `app-postgres` e `qdrant` saudáveis → `migrate` termina com sucesso (`depends_on: condition: service_completed_successfully`) → `api` e `worker` sobem → `api` saudável → `web` → `caddy`. Se `migrate` falha, `api` e `worker` não sobem. Só `migrate` aplica migrações; `api` e `worker` continuam recusando banco fora da revisão esperada e nunca migram (READMEs das apps).
- **Healthcheck** em todo serviço de longa duração; `caddy` só começa a encaminhar depois de `web` e `api` saudáveis.
- **Volumes nomeados** só para estado: `app_postgres_data`, `qdrant_data`, `caddy_data` (certificados e chaves ACME), `caddy_config`, e os volumes do Langfuse no perfil. Nenhum código nem segredo em volume.
- **Redes**: `edge` (caddy, web, api), `backend` com `internal: true` (api, worker, migrate, app-postgres, qdrant) e `egress` (api, worker), a única por onde saem as chamadas aos provedores de LLM. Postgres e Qdrant não têm rota para fora nem porta no host; administração por `docker compose exec`.
- **Limites de memória por serviço** (`mem_limit`, iniciais, confirmados pela medição da prova local na T-035):

  | Serviço | Limite |
  | --- | --- |
  | `caddy` | 256 MiB |
  | `web` | 512 MiB |
  | `api` | 4 GiB |
  | `worker` | 5 GiB |
  | `migrate` | 512 MiB |
  | `app-postgres` | 2 GiB |
  | `qdrant` | 2 GiB |

  Soma dos serviços contínuos: ≈ 13,8 GiB, deixando ≈ 2 GiB para o sistema e o cache de páginas na VM de 16 GiB. Se a medição mostrar pico acima de 85% de um limite, o limite sobe e o dimensionamento é revisto antes do deploy.
- **Reinício**: `restart: unless-stopped` nos serviços contínuos; `migrate` com `restart: "no"`.
- **Encerramento**: `stop_grace_period` da `api` acima do prazo do turno mais a drenagem (≥ 240 s) e do `worker` acima da duração típica de uma ingestão (≥ 600 s), porque o SIGTERM aguarda o trabalho corrente.

### 3. Caddy na borda

- **Só HTTPS**: o Caddy obtém e renova o certificado por ACME para o domínio público; requisições HTTP recebem redirecionamento permanente para HTTPS (DEP-PRX-001). Cabeçalho `Strict-Transport-Security`. Na prova local, sem domínio, o Caddy usa sua CA interna (`tls internal`) com o mesmo arquivo de configuração parametrizado.
- **Uma origem para web e API**: `https://<domínio>/api/*` vai para a `api`, o resto para a `web`. O prefixo `/api` é **removido** antes de chegar à API (`handle_path`), mantendo o mesmo contrato de rotas que a `apps/web` já usa em desenvolvimento (rewrite `/api/:path*` → `${TRAINING_API_ORIGIN}/:path*`). Em produção o `/api` não passa pela `web`.
- **SSE sem buffer** (DEP-PRX-001, ADR-0011 item 4): o `reverse_proxy` da API usa `flush_interval -1` e não comprime (`encode` não se aplica a `/api/*`).
- **Timeouts acima do turno**: com prazo do turno `T = API_CHAT_TURN_TIMEOUT_SECONDS`, todos os timeouts do caminho `/api/*` (leitura da resposta do upstream, escrita para o cliente) ficam em **pelo menos `T + 120 s`** (300 s com o padrão de 180 s). Aumentar `T` obriga a aumentar esses valores no mesmo deploy.
- **Tamanho do corpo**: `/api/*` limitado a 21 MiB (o envio aceita até 20 MiB, `documents_max_bytes`); a API continua aplicando os próprios limites (256 KiB no `/chat`).
- **Proxy confiável**: o `caddy` tem endereço fixo na rede `edge`, e o Uvicorn roda com `--proxy-headers --forwarded-allow-ips=<endereço do caddy>`. O Caddy sobrescreve `X-Forwarded-For`/`X-Forwarded-Proto` com o que viu; nenhum outro salto é confiável.
- Versão do Caddy fixada por tag e digest, publicada há 7 dias ou mais (ADR-0007).

### 4. Langfuse em perfil opcional

O Langfuse entra como perfil `langfuse` do arquivo de produção, com as mesmas imagens fixadas da `infra/compose.yaml`, sem porta pública: a interface é acessada por túnel SSH até o `127.0.0.1` da VM. Sem o perfil, a aplicação sobe e funciona sem exportar traces (ADR-0005). Ligar o perfil exige a VM de 32 GiB.

### 5. Critério medido para sair da VM única

Gera uma ADR nova que substitui esta. Basta um destes, **medido** na própria VM durante 7 dias de uso real, não estimado:

- memória: algum serviço acima de 85% do limite no p95, depois de o limite já ter subido uma vez, ou a VM sem memória livre para o cache de páginas do Postgres;
- CPU: média acima de 70% da VM por 30 minutos em horário de pico;
- chat: mais de 1% dos pedidos de turno recusados com 503 por `API_CHAT_MAX_ACTIVE_GLOBAL` com a API já no maior tamanho de VM disponível na região;
- fila: o critério de revisão da ADR-0012 (atraso típico acima de 1 minuto com o worker ocioso de CPU) com o worker já com `WORKER_CONCURRENCY` máximo que cabe na memória;
- disponibilidade: um requisito de tempo de recuperação menor do que restaurar o backup numa VM nova (medido no ensaio de restauração da T-035);
- disco: volumes acima de 70% da capacidade sem possibilidade de aumentar o disco da VM.

O primeiro passo é **aumentar a VM** (escala vertical); separar Postgres/Qdrant num serviço gerenciado ou numa segunda VM vem antes de qualquer orquestrador de cluster.

## Alternativas consideradas

| Opção | Por que não |
| --- | --- |
| Kubernetes (gerenciado ou k3s) | plano de controle, manifests, ingress e operação de cluster para um único operador e volume baixo; a escala que ele dá não é necessária (critério do item 5); fora do escopo da proposta |
| PaaS de contêiner (Cloud Run, App Runner, Fly.io, Render) | a `api` carrega o reranker na memória e o `worker` carrega Docling/torch: partida a frio cara e cobrança por memória alta; o SSE de minutos esbarra em limites de requisição de alguns provedores; o worker precisa de processo contínuo com `LISTEN`; Postgres e Qdrant teriam de ir para serviços gerenciados à parte, nem todos com região no Brasil |
| Serverless (funções por rota ou por etapa) | o mesmo motivo da ADR-0010: modelos pesados com partida a frio e estado do turno entre funções; SSE longo e fila com `LISTEN` não cabem no modelo |
| Nginx na borda | exige certificado gerido à parte (certbot, renovação, recarga) e configuração explícita de `proxy_buffering off`, `proxy_read_timeout` e cabeçalhos; o Caddy faz ACME e renovação sozinho e o SSE sem buffer é uma diretiva (`flush_interval -1`); decisão da proposta |
| Traefik na borda | equivalente ao Caddy em TLS automático, mas configuração por rótulos nos serviços espalha a regra da borda pelo compose; o Caddyfile concentra tudo num arquivo revisável |
| Expor a `web` e deixar a `web` encaminhar `/api/*` (rota proxy do Next) | um salto a mais no caminho do SSE, sujeito ao buffer e aos timeouts do Node; o Caddy encaminha direto para a API |
| Várias VMs desde o início (aplicação separada de dados) | dobra custo e operação sem medida que justifique; fica como primeiro passo do critério do item 5 |

## Consequências

- **Ponto único de falha aceito**: a VM caindo derruba tudo. A recuperação é o backup (DEP-BKP-001) restaurado numa VM nova; o tempo de restauração medido na T-035 é o RTO declarado no runbook.
- A `apps/web` precisa gerar o build `standalone` (`output: "standalone"` em `apps/web/next.config.ts`, pasta do papel `frontend`). É uma mudança de uma linha que a T-033 pede ao orquestrador; sem ela a imagem da `web` teria de levar o `node_modules` inteiro.
- A `api` roda um processo Uvicorn: os limites de turnos ativos por processo (`API_CHAT_MAX_ACTIVE_*`) valem para a instância inteira. Mais processos exigem revisar esses limites e a memória do reranker por processo.
- A rota proxy `/api/[...path]` da `apps/web` continua existindo para desenvolvimento, mas em produção não recebe tráfego, porque o Caddy encaminha `/api/*` antes.
- A API não tem rota de saúde dedicada. O healthcheck usa `GET /openapi.json` (preservado mesmo com `API_DOCS_ENABLED=false`); ele prova o processo no ar e o roteamento, mas não a composição do chat, que responde 503 se a configuração do chat falhar. A jornada do runbook cobre o chat; uma rota de prontidão que verifique a composição é melhoria para mudança própria do papel `rag-backend`.
- O host precisa liberar só 80/tcp e 443/tcp (e SSH para administração); Postgres, Qdrant e Langfuse não ficam acessíveis de fora.
- Caddy, as imagens base (Python, Node) e o Postgres/Qdrant de produção são dependências de build fixadas por versão e digest, sujeitas à carência de 7 dias (ADR-0007), aprovadas pela delegação do humano registrada no G1 desta mudança.
- Interface concreta (nomes, variáveis, healthchecks, portas, backup) no `design.md` da mudança `2026-12-01-deploy-producao`.
