# Revisão OpenAI — standalone da web / T-033

Data: 2026-12-02. Alteração frontend: google, dispatch `ctx_2bf9db038061`. Revisor: openai.
Base observada: HEAD `6df8e26`, com alteração local de uma linha em `apps/web/next.config.ts` e Dockerfile web ainda não versionado.

**Veredito da alteração frontend: Aprovado por inspeção.** A única inclusão é `output: "standalone"`, em `apps/web/next.config.ts:26`, compatível com o modo de empacotamento escolhido.

**Compatibilidade completa do Dockerfile atual: Falhou na análise estática**, pelo achado ST-01 abaixo. Não há aprovação da imagem nem evidência de build/runtime produzida por este revisor.

## ST-01 — P1 — Builder isolado da web não satisfaz o prebuild do monorepo

Locais: `apps/web/Dockerfile:8`, `:11` e `:12`; `apps/web/package.json:8`; `apps/web/scripts/check-openapi.mjs:9` e `:40`; `infra/compose.prod.yaml:284`.

O compose define contexto `../apps/web`, e o Dockerfile copia esse contexto para `/app` sobre a imagem Node Alpine. Em seguida, executa `npm run build`, que dispara obrigatoriamente `prebuild = node scripts/check-openapi.mjs`.

Esse script executa `uv run --package training-api python ...` para importar a API real e comparar seu OpenAPI com o versionado. O builder não instala/copia `uv`, Python ou o workspace Python da API. Além disso, calcula a raiz como dois níveis acima da pasta web; com a web relocada para `/app`, essa raiz vira `/`, não o monorepo. O contexto `apps/web` nem permite copiar os arquivos Python externos necessários. Assim, o builder descrito não tem os requisitos para concluir o prebuild e chegar à geração dos artefatos standalone.

Trata-se de incompatibilidade deduzida diretamente dos comandos/caminhos, **não de falha de build executada**. A prova real está com infraestrutura, conforme o despacho.

Correção necessária na integração da T-033: preparar uma etapa de build com contexto/layout do monorepo e as ferramentas/dependências necessárias para a conferência real de contratos, mantendo somente os artefatos web no runtime. Alternativamente, definir explicitamente uma etapa anterior equivalente de conferência real, obrigatória e rastreável, antes de um empacotamento que use seu resultado aprovado; não simplesmente retirar a guarda de divergência do caminho obrigatório. Após escolher o layout, conferir novamente os caminhos relativos de standalone e executar a prova da imagem.

## Artefatos standalone e caminhos no monorepo

**Passou por inspeção, condicionado à geração efetiva dos artefatos.** Com a estrutura atual do builder, a aplicação Node ocupa `/app` e seu lockfile npm fica nessa mesma raiz. Não há configuração de `outputFileTracingRoot` abrangendo a raiz Python. Portanto, a disposição esperada é `.next/standalone/server.js`, compatível com:

- `apps/web/Dockerfile:26`: copia o conteúdo de `.next/standalone` para `/app`;
- `:27`: copia `.next/static` para `/app/.next/static`;
- `:28`: copia `public` para `/app/public`;
- `:33`: inicia `node server.js` em `/app`;
- `:18`: define produção, porta 3000 e bind em `0.0.0.0`;
- `:12`: cria `public` antes do build, evitando COPY de diretório inexistente quando não há assets públicos.

A documentação da versão instalada, `apps/web/node_modules/next/dist/docs/01-app/03-api-reference/05-config/01-next-config-js/output.md`, confirma que standalone gera servidor mínimo e dependências rastreadas, mas requer cópia separada de `public` e `.next/static`. Esses dois diretórios estão contemplados no Dockerfile.

O código instalado do Next em `node_modules/next/dist/build/utils.js:1187` escreve o servidor em `standalone/<relative(tracingRoot, appDir)>/server.js`. Logo, **estar num monorepo não implica automaticamente `standalone/apps/web/server.js`**. Esse caminho depende da raiz de rastreamento efetivamente escolhida. Se a correção de ST-01 introduzir uma raiz de rastreamento superior, será preciso ajustar CMD e posição dos assets para o subdiretório resultante. Não recomendo adicionar `outputFileTracingRoot` indiscriminadamente só por existir o workspace Python.

Não inspecionei artefatos locais antigos como prova dessa nova configuração; nenhum standalone foi gerado nesta revisão.

## Segurança e preservação de comportamento

| Item | Status | Evidência |
| --- | --- | --- |
| Mudança exclusivamente standalone | Passou | Diff de `apps/web/next.config.ts`: uma inserção, zero remoções |
| CSP | Passou | `next.config.ts:5`–`:16` preservados; `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`; produção sem unsafe-eval |
| Cabeçalhos | Passou | `next.config.ts:18` e `:27` preservam CSP, X-Frame-Options DENY, Referrer-Policy e nosniff para `/:path*` |
| Ausência de rewrites | Passou | O objeto NextConfig mantém somente output e headers; não reintroduz proxy fallback |
| Configuração no servidor standalone | Passou | Next instalado serializa nextConfig no servidor gerado (`build/utils.js:1211`); não é necessário copiar next.config.ts para o runtime como fonte independente. A presença efetiva dos cabeçalhos em HTTP ainda exige prova da imagem |
| Validador inicial | Passou | `uv run validar-governanca`: 10 mudanças, 38 tarefas, 48 requisitos na spec viva |
| Build/testes/imagem/runtime | Não executado | Proibidos neste despacho; prova real atribuída à infraestrutura |

O unsafe-inline já existente na CSP não foi introduzido pelo standalone. Não há novo relaxamento de CSP nesta alteração. O Dockerfile conserva usuário `node` e cópia dos assets com ownership correspondente; isso é conferência estática, sem alegar que todos os requisitos DEP-IMG-001 foram provados.

## Limites e encaminhamento

A inclusão frontend pode ser aprovada tecnicamente. A imagem web permanece sem aprovação até resolver ST-01 e concluir a prova real de infraestrutura, incluindo inicialização do servidor, arquivos estáticos e cabeçalhos HTTP. O Dockerfile/compose são trabalho concorrente ainda em construção; o achado se refere aos arquivos observados nesta revisão, não a uma versão futura.

Nenhum build, teste, imagem ou serviço foi executado. Não alterei produto, casos, gates ou outros arquivos; escrevi somente este relatório, sem commit.
