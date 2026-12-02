# Reavaliação OpenAI R2 — T-030

Data: 2026-12-02. Implementador: google. Revisor: openai.
Commit revisado: `d31d831da4dbdf654d87a67b9a931e9fa001a853`.

**Veredito: Reprovado.** F1–F5: **Passou** na reavaliação das correções. F6: **Falhou**, pois permanece um redirecionamento aberto por normalização de segmentos do caminho. A reprovação anterior não pode ser encerrada integralmente nem convertida em aceite G4.

## Método e escopo

Comparei as correções com `revisao-openai.md`, li `relatorio-r2.txt`, `build-r2.txt`, `e2e-r2.txt`, `lint-r2.txt`, `vitest-r2.txt`, `casos-intactos-r2.txt` e `validador-r2.txt`, e conferi implementação e regressões. Os arquivos relevantes de proxy, cliente, autenticação, scripts e regressões da T-030 não diferiam do commit indicado. Há trabalho concorrente em documentos, chat e outras partes do checkout; não foi revisado nem alterado por este worker.

Executei o validador de governança no início, lint uma vez e `npm test` uma vez. Não executei build ou Playwright novamente. A reprodução adicional de F6 foi feita somente em memória, transpilando a função real e resolvendo sua saída com a API URL do Node; não houve requisição a domínio externo. Somente este relatório foi escrito; sem commit, alteração de produto ou de casos congelados.

## Achado ainda aberto

### F6 — P2 — A normalização produz uma nova URL relativa a protocolo

**Falhou** — `apps/web/src/api/client.ts:138` e `:145`; consumo em `apps/web/src/components/auth/LoginForm.tsx:66`.

A R2 bloqueia corretamente a entrada original com barra invertida, URLs absolutas, prefixo `//` e caracteres de controle. Porém, valida `resolved.origin` antes de devolver somente `resolved.pathname + resolved.search + resolved.hash`. A normalização de segmentos `.`/`..` pode produzir um pathname que **começa com `//`**, mesmo que a entrada não comece assim. Ao devolver esse pathname isolado a `router.replace`, ele passa a representar uma origem externa.

Exemplo de link: `/entrar?proximo=%2Fa%2F..%2F%2Fexample.org`. O login recebe `/a/..//example.org`; a função resolve inicialmente para `https://training.example//example.org`, cuja origem confere, mas retorna `//example.org`. O roteador então resolve esse retorno para `https://example.org/`. O Next instalado usa `new URL(href, location.href)` em `node_modules/next/dist/client/components/sequential-router-queue.js:85`, seguido da identificação de URL externa.

Reprodução local com `sanitizeNextPath(input, "https://training.example")` do código revisado:

```json
{"input":"/a/..//example.org","output":"//example.org","destination":"https://example.org/"}
{"input":"/.//example.org","output":"//example.org","destination":"https://example.org/"}
{"input":"/a/%2e%2e//example.org","output":"//example.org","destination":"https://example.org/"}
{"input":"/\\example.org","output":"/documentos","destination":"https://training.example/documentos"}
```

Correção necessária: conferir também a representação final devolvida ao roteador, rejeitando pathname normalizado que começa com `//` (ou usando outra representação que preserve a origem de forma inequívoca). A saída final deve, ao ser resolvida de novo como o roteador faz, manter a origem permitida. Acrescentar regressões para os três exemplos acima e para caminhos internos legítimos. Os testes novos cobrem a entrada original e entradas externas diretas, mas não essa segunda interpretação da saída normalizada.

## Reavaliação por achado

| Achado | Status | Código e evidência |
| --- | --- | --- |
| F1 — Corpo ilimitado no proxy | Passou | `apps/web/src/app/api/[...path]/route.ts:98` recusa Content-Length excessivo antes de abrir upstream; `:228` lê por stream; `:241` conta bytes reais e interrompe acima do teto, inclusive sem Content-Length. Padrão 21 MiB. Regressões de 413 com tamanho declarado e stream passaram. Não há mais `arrayBuffer()` do corpo inteiro |
| F2 — CSRF após reload/nova aba e falha de Sair | Passou | `apps/web/src/api/client.ts:32` recupera CSRF por GET no-store e `:78` o obtém antes de mutações autenticadas. `PublicOnlyShell.tsx:14` permite reautenticação e `:31` exige CSRF disponível/recuperável antes de redirecionar. `AccountHeader.tsx:25` só conclui saída em sucesso/401; demais erros preservam a sessão e exibem alerta. Regressões locais passaram e `e2e-r2.txt` registra reload + logout e nova aba + troca de senha com API real |
| F3 — Host e encaminhamento forjados | Passou | `route.ts:119` remove Host, Forwarded, X-Real-IP e X-Forwarded-* recebidos. `:135` e `:136` reconstroem autoridade/esquema a partir de TRAINING_PUBLIC_ORIGIN. O destino da conexão continua fixado em TRAINING_API_ORIGIN. Regressão com Host e cabeçalhos falsificados passou. Requer configuração correta da origem pública em produção |
| F4 — Tokens de Connection | Passou | `route.ts:61` extrai tokens; `:121` remove os da requisição e `:172` os da resposta, além da lista fixa. Regressão HTTP nas duas direções passou |
| F5 — Guarda OpenAPI no build | Passou | `apps/web/package.json:8` conecta check-openapi ao prebuild. `apps/web/scripts/check-openapi.mjs:59` falha em divergência da API e `:78` em divergência dos tipos gerados, sem substituir os arquivos versionados. Regressão de divergência passou; `build-r2.txt` registra prebuild e build bem-sucedidos |
| F6 — Redirecionamento aberto | Falhou | Vetor original corrigido, mas normalização permite os vetores reproduzidos acima; `client.ts:145` devolve pathname começando com `//` |

A proteção backend permanece necessária: se a recuperação de CSRF falha, o middleware ainda pode enviar uma requisição sem token, que a API recusa. Isso não reabre o defeito original F2: o fluxo de sessão expirada permite novo login e a falha de logout não é apresentada como saída concluída. O teste cujo título menciona erro 500 ou rede simula especificamente 500; a captura de falha de rede foi conferida por inspeção, sem afirmar uma execução separada desse cenário.

## Verificações executadas e evidências consultadas

| Verificação | Status | Resultado |
| --- | --- | --- |
| Validador inicial | Passou | `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva` |
| `npm run lint` — execução do revisor | Passou | Exit 0, sem erros ou avisos |
| `npm test` — execução do revisor | Passou | Exit 0; 6 arquivos, 40/40 casos; 4,97 s; inclui 10 regressões T-030 e casos de outras tarefas presentes no checkout compartilhado |
| Casos congelados da T-030 | Passou | 7/7 SHA-256 recalculados conferem com a tarefa e `casos-intactos-r2.txt` |
| Build R2 — evidência do executor | Passou | `build-r2.txt` registra prebuild de conferência e Next build concluídos |
| Playwright R2 — evidência do executor | Passou | `e2e-r2.txt` registra 13/13 contra API real, incluindo as quatro regressões R2 e acessibilidade das telas de conta |
| Build/Playwright — nova execução do revisor | Não executado | Mantidas as provas registradas pelo executor; nenhuma repetição nesta revisão |
| Reprodução complementar de F6 | Falhou | A função real retorna `//example.org` nos três vetores normalizados; a segunda resolução muda a origem |

O build/evidências de suíte incluem código de chat/documentos de trabalho concorrente. Não são tratados como prova de que esse código pertence ao commit d31d831 ou foi revisado nesta tarefa. Os 40 testes verdes não provam ausência do vetor adicional F6.

As melhorias complementares constam no commit: `.npmrc` fixa a data limite de resolução; login passou a ter `CsrfResponse` no OpenAPI; cabeçalhos CSP, X-Frame-Options, Referrer-Policy e nosniff foram adicionados. A reavaliação específica do papel seguranca-llm continua independente deste parecer OpenAI. Não houve nova consulta de datas de dependências: package-lock e versões não foram alterados pela R2.

## Encaminhamento

Corrigir a saída normalizada de `sanitizeNextPath`, acrescentar regressões pelo fluxo de governança e submeter a correção a nova revisão independente. F1–F5 podem ser considerados resolvidos neste escopo; F6 permanece aberto. Nenhum G4 ou atualização do frontmatter foi realizado por este revisor.
