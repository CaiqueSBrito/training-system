# Reavaliação OpenAI — imagem web standalone / T-033

Data: 2026-12-02. Revisor: openai; autoria revisada: google. Dispatch: `ctx_a5b108b2282b`, tarefa Orca `task_eb7c152483ea`. Checkout compartilhado com alterações e commits concorrentes; HEAD observado ao conferir a entrega: `e0d3451`. A tentativa `ctx_0f6cfa37a45d` não produziu relatório e não é tratada como revisão concluída.

**Veredito: ST-01 resolvido; empacotamento standalone aprovado tecnicamente com ressalvas de evidência abaixo.** O build e o funcionamento focal da web têm status **Passou** na evidência R3 do executor, conferida com os arquivos atuais. Isso não aprova integralmente a T-033, a segurança das dependências, a pilha de produção ou qualquer gate.

## ST-01 — fechamento

**Passou.** `infra/compose.prod.yaml:281`–`:286` usa contexto `..` e `apps/web/Dockerfile`. O builder mantém `/repo/apps/web`, portanto `repoRoot = ../..` de `scripts/check-openapi.mjs` aponta para `/repo`. Copia o workspace Python necessário, instala uv/Python/Node, `libpq5` e sincroniza `training-api` e `training-observability`.

`apps/web/Dockerfile:43` chama `UV_FROZEN=1 UV_NO_SYNC=1 npm run build`, e `package.json` mantém `prebuild = node scripts/check-openapi.mjs`. O script importa `create_app`/`ApiSettings` da API real via `uv run --package training-api`, gera `app.openapi()`, compara com `openapi.json` e regenera os tipos em diretório temporário para comparar com `src/api/schema.d.ts`. Não há substituição da API pelo snapshot nem remoção da guarda: o snapshot é o objeto da comparação. A configuração de exportação sem conexão de banco não substitui a implementação da API.

`build-web-st01-r3.txt:225`–`:274` registra o comando obrigatório, a execução de `prebuild`, a mensagem `OpenAPI e src/api/schema.d.ts conferidos com a apps/api.`, seguida de `next build` e conclusão. A etapa final de build foi executada, não consta como cache. As três falhas anteriores permanecem **Falhou**: `build-web-standalone.txt` (`uv ENOENT`), `build-web-st01.txt` (`no pq wrapper available`) e `build-web-st01-r2.txt` (`training_observability` ausente). R3 não apaga esse histórico.

## Conferência do empacotamento e runtime

| Item | Status | Fundamentação e limite |
| --- | --- | --- |
| Bases e dependências de aplicação congeladas | Passou | Bases uv/Python/Node fixadas por digest; `uv sync --frozen --no-dev --no-editable`, `npm ci` com package-lock e `UV_FROZEN=1 UV_NO_SYNC=1` no prebuild. R3 mostra esses comandos. Não há resolução nova deliberada dos locks neste Dockerfile. |
| Política de carência nos arquivos de origem | Passou | `pyproject.toml` tem `exclude-newer = "7 days"`; `uv.lock` registra `exclude-newer-span = "P7D"`; `apps/web/.npmrc` tem `before=2026-11-24`. São configurações de resolução, não prova individual de datas de publicação. |
| Carência efetiva de todas as versões/bases | Bloqueado | Falta evidência de datas de publicação vinculadas a todos os digests e versões. `prova-web-st01.md` declara data somente para Node; os logs de build não demonstram a idade dos pacotes. Não atribuo conformidade completa por inferência de tag. |
| Runtime standalone | Passou | `next.config.ts:26`, Dockerfile `:57`–`:64` e R3: cópia de standalone para `/app`, CMD `node server.js` e inicialização HTTP concluída. |
| Assets | Passou | Cópias separadas de `.next/static` e `public`, com criação de `public` antes do build; R3 registra CSS real em `/_next/static/chunks/00zktv-ky4fc2.css`, HTTP 200, 8381 bytes, `text/css`. Não prova todos os assets individualmente. |
| Sem toolchain, segredos ou testes no runtime | Passou | Base final Node independente do builder Python, remoção de npm/npx/corepack/yarn e cópia somente dos artefatos web. `.dockerignore` raiz exclui ambientes, segredos e testes. R3 registra `LAYER_AUDIT_OK`; `prova-web-st01.md` descreve as exclusões verificadas. O log bruto não inclui o comando completo da auditoria nem inventário por arquivo, portanto a auditoria é evidência do executor, não uma varredura independente deste revisor. |
| Usuário não root e restrições | Passou | `USER node`, ownership node:node; R3 registra `user=node`, UID 1000 e execução read-only/cap_drop ALL/no-new-privileges. Compose mantém essas restrições e tmpfs em `/tmp`. |
| Cabeçalhos HTTP | Passou | `next.config.ts` aplica CSP, DENY, strict-origin-when-cross-origin e nosniff a `/:path*`; R3 registra todos em GET `/` 200, CSP de produção sem unsafe-eval. Unsafe-inline preexistente permanece. Não é prova TLS/Caddy nem de cada rota. |

A imagem identificada na R3 é `ghcr.io/caiquesbrito/training-system/web:t033-local-test`, digest registrado `sha256:49470f99cdca2e081b048018f6fcef006d36fcf3731bcd594219f013764eb973`. A revisão compara arquivos e logs; não reconstruiu nem inspecionou novamente o contêiner.

## Ressalvas para o coordenador

1. **Carência e reprodução:** `apps/web/.npmrc` só entra no builder em `COPY apps/web ./` depois de `npm ci` (`Dockerfile:39`–`:42`). Logo não se pode afirmar que essa instalação carregou o cutoff npm do projeto. `npm ci` preserva o lock existente; a ausência do arquivo não demonstra que uma versão jovem foi instalada. É necessário comprovar a resolução original do lock sob carência e as datas das bases; copiar `.npmrc` antes de `npm ci` preservaria a configuração no passo de instalação. Além disso, `apt-get install libpq5` não fixa versão/repositório por snapshot: os locks e digests não tornam toda a etapa de sistema operacional reproduzível.
2. **Alertas já presentes no resultado R3:** `npm ci` registra **1 critical severity vulnerability**, sem pacote/advisory ou alcance, e `EBADENGINE` para jsdom, undici e w3c-xmlserializer no Node 22.15.0. O build passou apesar desses avisos; não foi executada análise de vulnerabilidade nem suíte de testes para classificá-los. Identificação/triagem da vulnerabilidade e compatibilidade do ambiente de testes ficam **Não executado** nesta revisão. Não há base para declarar runtime vulnerável especificamente, segurança aprovada ou testes compatíveis.
3. **Governança inicial: Falhou.** `uv run validar-governanca` retornou exit 1 por divergência dos hashes aprovados de `infra/tests/test_dep_bd_papeis.py`, `test_dep_bkp_backup.py` e `test_dep_top_compose.py` na T-033. A tarefa contém narrativa de autorização por delegação, mas o validador ainda acusa divergência. Cabe ao coordenador reconciliar os registros; nenhum caso ou frontmatter foi alterado aqui. Isso impede alegar validador verde e não invalida retroativamente o build focal web.
4. **API e worker: Não executado** para reconstrução e prova operacional após as alterações preventivas. A instalação adicional de `libpq5` e de `training-observability` está descrita em `prova-web-st01.md`, mas o êxito da web não comprova essas imagens. Não atribuo aprovação de build/runtime a elas.

## Limites da entrega

Leitura de AGENTS, pipeline, tarefa, Dockerfiles, compose, configuração Next, scripts/locks e evidências existentes; nenhum build, teste, serviço ou auditoria nova executado. Apenas o validador de governança exigido na retomada foi executado, com falha registrada acima. Único arquivo escrito por este despacho: este relatório; sem commit, alteração de gate ou edição dos demais arquivos.
