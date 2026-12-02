# Prova do Langfuse na pilha de produção — OBS-TRC-001 (T-021, condição 1)

- **Data (UTC)**: 2026-12-02
- **Papel**: `avaliacao-observabilidade`
- **Status OBS-TRC-001**: `Bloqueado`
- **Chamadas a provedores pagos de LLM**: `0` (interrompido antes do turno de chat ao constatar bloqueios no produto e na subida do Langfuse)
- **Imagem inspecionada**: `ghcr.io/caiquesbrito/training-system/api:t033-local-test` (`4d9fdf69d73a`)

## Bloqueios encontrados

### 1. Produto (`apps/api/src/training_api/chat_runtime.py:44`) não exporta traces ao Langfuse
Tanto no working tree atual quanto dentro da imagem `ghcr.io/caiquesbrito/training-system/api:t033-local-test`, `ChatRuntime.__init__` instancia um `TracerProvider()` sem exportador:

```python
self.provider = TracerProvider()  # local: nenhum exportador Langfuse
self.resources.callback(self.provider.shutdown)
```

Embora `training_observability` esteja instalado na imagem (`/app/.venv/lib/python3.13/site-packages/training_observability/__init__.py`) e `infra/compose.langfuse.yaml` injete `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_TRACING_ENVIRONMENT` e `LANGFUSE_RELEASE` no serviço `api`, `ChatRuntime` nunca chama `training_observability.configure_observability(...)` nem lê essas variáveis. O mesmo ocorre em `packages/generation/src/training_generation/cli.py:70` (`provider=TracerProvider()`).

Consequência: executar um turno real de chat pela API atrás do Caddy nessa imagem gastaria chamadas reais de LLM sem exportar nenhum span `chat_turn` / E1–E12 para o Langfuse.

### 2. `langfuse-web` sofre V8 OOM e falha `up -d --wait` com `mem_limit: 1g` (`infra/compose.prod.yaml:562`)
Na subida limpa do perfil `langfuse` com `infra/compose.prod.yaml` + `infra/compose.langfuse.yaml` (projeto descartável `t021-langfuse-probe`, segredos sintéticos gerados na hora), `docker compose ... up -d --wait langfuse-web langfuse-worker` falhou com código `1` após ~48 s (`container t021-langfuse-probe-langfuse-web-1 is unhealthy`).

Causa raiz nos logs de `langfuse-web` (veja `langfuse-web-oom.txt`):
- O V8 atingiu o limite de heap (~503 MB, derivado do cgroup `mem_limit: 1g` sem `NODE_OPTIONS` / limite maior) em ~9 s:
  `FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory`
- O contêiner reiniciou repetidamente (`RestartCount=2`, `OOMKilled=false` pois o próprio V8 abortou antes do OOM killer do kernel).
- Mesmo após subir momentaneamente entre reinícios, `langfuse-web` já consumia `726.3 MiB / 1 GiB` (`70.93%`) ocioso, sem tráfego.
- A máquina local de teste dispunha de `14 GiB` de RAM total (`7.6 GiB` disponíveis antes da subida; `6.2 GiB` disponíveis com os 6 contêineres do Langfuse no ar; `4.0 GiB` de swap quase integralmente ocupado).

### 3. `infra/compose.langfuse.yaml` não expõe `LANGFUSE_INIT_*` para provisionamento declarativo
`infra/compose.langfuse.yaml` exige `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` (linhas 75–76 e 88–89) para `api` e `worker` antes mesmo de o `langfuse-web` estar acessível, mas não mapeia variáveis `LANGFUSE_INIT_ORG_*`, `LANGFUSE_INIT_PROJECT_*` (incluindo `LANGFUSE_INIT_PROJECT_PUBLIC_KEY` e `LANGFUSE_INIT_PROJECT_SECRET_KEY`) nem `LANGFUSE_INIT_USER_*` no serviço `langfuse-web` (linhas 61–65).

## Comandos executados

1. Inspeção do runtime dentro da imagem `api:t033-local-test`:
   ```bash
   docker run --rm --entrypoint python ghcr.io/caiquesbrito/training-system/api:t033-local-test \
     -c "import inspect, training_api.chat_runtime as m; print(inspect.getsource(m))"
   docker run --rm --entrypoint python ghcr.io/caiquesbrito/training-system/api:t033-local-test \
     -c "import training_observability; print(training_observability.__file__)"
   ```
2. Subida descartável do perfil `langfuse` com segredos sintéticos em arquivo temporário `0600` fora do repositório (`/tmp/t021-langfuse-probe.*.env`):
   ```bash
   docker compose -p t021-langfuse-probe \
     -f infra/compose.prod.yaml \
     -f infra/compose.langfuse.yaml \
     --env-file "$ENV_FILE" \
     --profile langfuse \
     up -d --wait langfuse-web langfuse-worker
   ```
   Resultado: exit code `1` (`container t021-langfuse-probe-langfuse-web-1 is unhealthy`).
3. Coleta de estado, memória (`docker stats --no-stream`), `free -h`, `docker inspect` e logs do OOM (registrados em `docker-stats-langfuse.txt` e `langfuse-web-oom.txt`).
4. Limpeza completa:
   ```bash
   docker compose -p t021-langfuse-probe \
     -f infra/compose.prod.yaml \
     -f infra/compose.langfuse.yaml \
     --env-file "$ENV_FILE" \
     --profile langfuse \
     down -v --remove-orphans
   rm -f /tmp/t021-langfuse-probe.*.env
   ```
   Verificado: `0` contêineres, `0` volumes e `0` redes remanescentes de `t021-langfuse-probe`.

## Memória observada dos serviços do Langfuse (`docker stats --no-stream`)

| Serviço | CPU % | Uso / Limite (`compose.prod.yaml`) | % do limite |
| --- | --- | --- | --- |
| `langfuse-web` | `1.60%` | `726.3 MiB / 1 GiB` | `70.93%` (com `RestartCount=2` por V8 OOM) |
| `langfuse-worker` | `1.00%` | `429.3 MiB / 1 GiB` | `41.92%` |
| `clickhouse` | `3.21%` | `326.1 MiB / 4 GiB` | `7.96%` |
| `langfuse-postgres` | `0.13%` | `78.41 MiB / 1 GiB` | `7.66%` |
| `minio` | `0.00%` | `66.29 MiB / 512 MiB` | `12.95%` |
| `redis` | `0.42%` | `7.875 MiB / 512 MiB` | `1.54%` |
| **Total (6 serviços)** | — | **~`1.63 GiB`** | — |

## Arquivos que precisam de ajuste antes de repetir a prova

1. `apps/api/src/training_api/chat_runtime.py` (papel `rag-backend`): inicializar `training_observability.configure_observability(...)` quando `LANGFUSE_HOST` / `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` estiverem configurados, usando `obs.tracer_provider` na `GenerationService` e `ChatPipeline`, com `obs.shutdown()` no `ExitStack` (e opcionalmente o mesmo em `packages/generation/src/training_generation/cli.py`), e reconstruir a imagem `api:t033-local-test`.
2. `infra/compose.prod.yaml` (papel `avaliacao-observabilidade`): aumentar `mem_limit` de `langfuse-web` (de `1g` para pelo menos `2g`, compatível com a VM de 32 GiB exigida para o perfil `langfuse` na ADR-0019 / `docs/operacao/deploy.md`) para evitar o V8 heap OOM durante inicialização/migrações.
3. `infra/compose.langfuse.yaml` (papel `avaliacao-observabilidade`): expor opcionalmente `LANGFUSE_INIT_*` (sem obrigar em produção já inicializada, usando `${VAR:-}`) se o provisionamento declarativo de projeto/chaves fizer parte do fluxo suportado.
