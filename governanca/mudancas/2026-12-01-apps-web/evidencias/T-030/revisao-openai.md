# Revisão independente OpenAI — T-030

Data: 2026-12-01. Autor da implementação: google. Revisor: openai.
Snapshot: `ce2b432ef83d0a70f246e1d1919c63a239af1464`.
Veredito: **Reprovado**. Status da revisão dos requisitos: **Falhou** pelos achados abaixo; testes verdes não os cobrem. Nenhum aceite G4 é concedido.

## Escopo e método

Leitura de `AGENTS.md`, `apps/web/AGENTS.md`, pipeline, papel frontend, proposta, delta, T-030, evidências existentes e código de `apps/web`. Consulta somente leitura da API para conferir sessão/CSRF e validação de origem. Os arquivos de `apps/web` não tinham diferenças em relação ao commit revisado. Há alterações concorrentes fora desse escopo, preservadas.

Executei `uv run validar-governanca` no início, `npm run lint` uma vez e `npm test` uma vez. Não executei build nem Playwright nesta revisão. Não instalei dependências, não iniciei serviços e não alterei produto, casos congelados ou frontmatter. A única escrita intencional desta revisão é este relatório.

## Achados

### F1 — P1 — Corpo sem limite antes de alcançar a API

**Falhou** — `apps/web/src/app/api/[...path]/route.ts:49` e `:50`.

Qualquer POST/PUT/PATCH/DELETE em `/api/*` executa `await request.arrayBuffer()` e cria um `Buffer` antes de encaminhar a requisição. Não há teto, conferência de Content-Length, contagem durante leitura ou resposta 413. Um cliente não autenticado pode enviar um corpo arbitrariamente grande, inclusive sem Content-Length, consumindo a memória do processo Next antes das proteções da API. O limite do upload no backend não protege essa alocação anterior.

Correção necessária: limite explícito no proxy, aplicado durante leitura e também a corpos sem Content-Length; abortar ao exceder o teto e responder 413. Conferir rejeição antes de encaminhar e manutenção do envio legítimo até o limite autorizado.

### F2 — P1 — Perda de CSRF impede sair e recuperar a sessão

**Falhou** — `apps/web/src/components/auth/PublicOnlyShell.tsx:17`; pontos associados: `ProtectedShell.tsx:33`, `AccountHeader.tsx:20`, `ChangePasswordForm.tsx:54` e `apps/web/src/api/client.ts:11`.

Após login, recarregar a aba ou abrir uma nova aba conserva o cookie HttpOnly, mas zera o token CSRF do módulo. `GET /users/me` continua 200 e libera a área protegida. Sair ou alterar senha então envia POST sem `X-CSRF-Token`; a API retorna 403 sem revogar a sessão. A interface redireciona a `/entrar?sessao_expirada=1`, porém `PublicOnlyShell` vê o cookie ainda válido e imediatamente devolve o usuário a `/documentos`. O usuário fica sem conseguir renovar o token pelo login, sair ou alterar a senha. O mesmo tratamento de logout limpa o token e redireciona mesmo em erro de rede/5xx, deixando a sessão ativa e criando situação semelhante.

Isso contradiz WEB-CTA-001 e a estratégia de recuperação descrita em `interface.md`. Não é necessário persistir CSRF para corrigir: permitir reautenticação quando falta o token, impedir o envio de operações protegidas sem ele e tratar falhas de logout sem anunciar/assumir encerramento. Incluir regressões para reload, nova aba, 403 e falha de rede. Login/cadastro iniciais não possuem token e usam a proteção de origem da API; a falha aqui é nas operações já autenticadas.

### F3 — P2 — Autoridade e cabeçalhos de encaminhamento controlados pelo cliente

**Falhou** — `apps/web/src/app/api/[...path]/route.ts:35` e `:44`.

O proxy repassa todos os cabeçalhos não presentes na lista fixa e explicitamente reutiliza o `Host` recebido, sem validar uma autoridade pública configurada. Também conserva `X-Forwarded-Host`, `X-Forwarded-Proto` e similares recebidos. Assim, uma requisição com Host forjado chega à API com essa autoridade; o host fixo da conexão upstream não impede essa adulteração do cabeçalho. A API compara `Origin` com `request.base_url` em `apps/api/src/training_api/browser.py:23`, e o ambiente E2E habilita confiança em proxy headers de localhost. O proxy constitui, portanto, uma fronteira de confiança que atualmente aceita metadados fornecidos pelo chamador.

Correção necessária: validar o Host público contra configuração confiável e construir os cabeçalhos necessários a partir dessa configuração e de proxies explicitamente confiáveis, removendo valores encaminhados do cliente. Preservar suporte a HTTPS e portas públicas. Não se afirma que isso permita roubar sessão ou contornar CSRF por um navegador comum; o defeito comprovado é o repasse de Host/metadados forjados, expressamente vedado no escopo desta revisão.

### F4 — P2 — Filtro hop-by-hop ignora os nomes declarados em Connection

**Falhou** — `apps/web/src/app/api/[...path]/route.ts:8`, `:37` e `:71`.

A lista fixa remove `Connection`, mas não os cabeçalhos que seu valor declara como específicos daquela conexão. Por exemplo, `Connection: x-interno` junto de `X-Interno: valor` faz `X-Interno` chegar ao upstream. O mesmo erro existe no retorno: um cabeçalho nomeado por `Connection` do upstream é repassado ao navegador. Remover somente o campo Connection perde a informação necessária para filtrar seus tokens.

Correção necessária: extrair os tokens de Connection em cada direção e excluí-los junto da lista fixa, antes de construir os cabeçalhos de saída. Acrescentar regressão em ambas as direções.

### F5 — P2 — Build não confere divergência do OpenAPI

**Falhou** — `apps/web/package.json:8` e `:15`; conferência isolada em `apps/web/tests/openapi-tipos.test.ts:52`.

`build` executa somente `next build`. A comparação do OpenAPI corrente com o snapshot e a comparação dos tipos gerados existem exclusivamente no Vitest; não há prebuild ou chamada equivalente no build. Uma alteração da API que não toque o TypeScript do consumidor pode deixar `openapi.json` e `schema.d.ts` antigos e ainda permitir build bem-sucedido. O teste de divergência funciona quando invocado, mas o delta WEB-TIP-001 exige que **o build falhe** nessa condição.

Correção necessária: integrar a conferência sem regeneração silenciosa ao caminho obrigatório de build. Comprovar que uma divergência provoca falha desse comando, preservando os casos congelados.

### F6 — P2 — Caminho de retorno permite redirecionamento externo

**Falhou** — `apps/web/src/api/client.ts:63`; uso em `apps/web/src/components/auth/LoginForm.tsx:74`.

`sanitizeNextPath` aceita `/\\example.org`: começa com `/` e não começa com `//`. A URL normalizada pelo navegador é `https://example.org/`, e o valor aceito segue para `router.replace` após o login. Um link `/entrar?proximo=%2F%5Cexample.org` pode, portanto, conduzir o usuário para outra origem depois de autenticar. Trata-se de redirecionamento aberto no cliente, não de SSRF do proxy.

Foi feita uma demonstração local somente em memória com a função real transpilada e `new URL`, sem navegar ou acessar o domínio:

```json
{"input":"/\\example.org","sanitized":"/\\example.org","destination":"https://example.org/"}
```

Correção necessária: normalizar contra a origem pública e exigir igualdade de origem, recusando barras invertidas e caracteres de controle; retornar apenas pathname/search/hash seguros. Adicionar regressão para esse valor e variantes.

## Verificações e limites da evidência

| Verificação | Status | Resultado |
| --- | --- | --- |
| Validador inicial | Passou | `governança OK: 10 mudança(s), 36 tarefa(s), 48 requisito(s) na spec viva` |
| `npm run lint` nesta revisão | Passou | Exit 0, zero erros, **um aviso** em `RegisterForm.tsx:56` (`@next/next/no-location-assign-relative-destination`); diverge da afirmação anterior de zero avisos |
| `npm test` nesta revisão | Passou | Exit 0; 3 arquivos, 14/14 casos; duração 4,33 s |
| WEB-TIP-001 completo | Falhou | Tipos gerados/cliente openapi-fetch e testes de divergência presentes e verdes; build obrigatório sem guarda (F5) |
| WEB-CTA-001 completo | Falhou | CSRF exclusivamente em memória e middleware presentes; mensagens iguais para credenciais inválidas e 429 conferidas; sessão após reload/falha de saída não funciona (F2) |
| WEB-TXT-001 nas telas entregues | Passou | Interpolação textual React, sem renderizador HTML/Markdown; lint proíbe `dangerouslySetInnerHTML`/`innerHTML`; caso XSS e teste negativo do lint passaram |
| WEB-ACS-001: inspeção de código e evidência anterior | Passou | pt-BR, labels, skip link, foco visível e CSS responsivo presentes; `e2e.txt` registra axe e 360 px nas quatro telas |
| WEB-ACS-001: nova execução no navegador pelo revisor | Não executado | Não foi autorizada/solicitada nova rodada Playwright; evidência existente não é apresentada como execução própria nem como auditoria manual integral WCAG |
| Casos congelados | Passou | 7/7 SHA-256 conferem com os hashes atuais da T-030; mudança de seletor e espera do login registrada em `alteracao-caso-seletor.txt` |
| Carência de dependências | Passou | Leitura do lock: 501 nomes, 525 pares pacote/versão; datas consultadas no registro npm, todas até `2026-11-24T00:00:00Z` |
| Ausência de mock de API em produto | Passou | Cliente chama a API real; dublês de fetch somente nos testes; exportação OpenAPI não abre banco nem substitui endpoint |
| Cookie `__Host-` e Set-Cookie | Passou | Cookie da requisição é repassado; valores Set-Cookie em array são adicionados individualmente sem reescrever atributos; `e2e.txt` comprova ciclo real de conta com cookie Secure/HttpOnly. Não houve nova prova HTTP de múltiplos cookies nesta revisão |
| Host forjado, hop-by-hop e limite do corpo | Falhou | F1, F3 e F4 |
| Destino fixo do proxy / SSRF | Passou | Hostname/porta vêm de TRAINING_API_ORIGIN; path é composto por segmentos codificados e busca; Host do cliente não define destino da conexão; não segue redirects upstream |
| Streaming SSE: inspeção | Passou | `route.ts:89` encaminha chunks por ReadableStream sem aguardar o corpo inteiro da resposta |
| Streaming SSE: prova temporal real | Não executado | Casos E2E da T-030 cobrem conta, não SSE; não há evidência de chegada incremental em rede. Implementação também não aplica backpressure explícito ao upstream |
| Build e Playwright nesta revisão | Não executado | Consultados `build.txt` e `e2e.txt` existentes (build e 9/9), sem repetição |
| Revisão obrigatória pelo papel seguranca-llm | Não executado | Não há parecer desse papel na pasta T-030; esta revisão OpenAI não substitui a revisão Anthropic exigida pela tarefa; não foram iniciados helpers |

Consulta de datas: `https://registry.npmjs.org/<pacote>`, campo `time[versão]`, incluindo dependências transitivas e opcionais do lock. Duas consultas inicialmente tiveram timeout e foram concluídas em consulta complementar: `@babel/helper-compilation-targets@7.29.13` publicado em `2026-11-04T16:35:03.800Z` e `@babel/types@7.29.15` em `2026-11-20T17:25:50.254Z`. Nenhuma resolução ou instalação foi realizada. A evidência do autor registra `npm install --before=2026-11-24`; não existe configuração persistente `.npmrc` na pasta web, portanto futuras resoluções também precisam aplicar explicitamente essa carência.

O OpenAPI de login gera resposta `unknown` (`schema.d.ts:672`), de modo que a extração defensiva de `csrf_token` em `LoginForm.tsx:13` não tem garantia estática do formato de resposta. A API deve fornecer esse contrato antes de alegar tipagem completa dessa resposta; não foi alterada nesta revisão. Os demais contratos usados são referenciados nos tipos gerados.

A rota `/documentos` contém apenas a área protegida e uma mensagem de funcionalidade futura (`apps/web/src/app/documentos/page.tsx:12`), conforme o corte de conta da T-030. Não contém lista ou upload fictícios e não comprova a entrega de WEB-DOC-001, que pertence à etapa seguinte.

## Encaminhamento

Corrigir F1–F6 e registrar casos permanentes de regressão pelo fluxo da governança, com autorização para qualquer alteração de caso já congelado. Completar a revisão de segurança obrigatória e obter revisão independente das correções antes de G4. Nenhum arquivo de implementação foi corrigido por este revisor e nenhum commit foi criado.
