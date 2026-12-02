# Reavaliação OpenAI R3 — T-030

Data: 2026-12-02. Implementador: google. Revisor: openai.
Commit: `3887d700076214798eaabe09c331da1687d77c6d`.

**Veredito técnico das correções F1–F6: Aprovado.** Não identifiquei achado de código pendente nesses seis itens. **A prova focal executada nesta revisão: Falhou**, com 24 testes aprovados e um timeout. Portanto, este parecer não declara a execução atual integralmente verde e não concede G4.

## Escopo e método

Li o diff da R3, os arquivos relevantes de proxy, cliente e componentes de conta, a reavaliação OpenAI R2, o parecer seguranca-llm R2 e as evidências `*-r3.txt`. Os arquivos relevantes desta revisão não diferiam do commit informado. Alterações concorrentes de documentos, chat, worker e infraestrutura foram preservadas e ficam fora deste parecer.

Executei o validador de governança inicial, uma demonstração local da função real de sanitização e uma única focal Vitest com os quatro arquivos da T-030. Não repeti testes para obter sucesso, não ajustei timeout, não rodei build/Playwright nem instalei dependências. Somente este relatório foi escrito, sem commit e sem alterar casos ou frontmatter.

## F6 — normalização e redirecionamento externo

**Passou.** `apps/web/src/api/client.ts:150` confere o pathname normalizado antes de devolvê-lo; `:153` rejeita `//`; `:157` limita os destinos a prefixos internos. A conferência do caminho decodificado em `:162` recusa barras invertidas/controles e caminhos não permitidos. Finalmente, `:181` resolve de novo a representação final e exige a mesma origem e caminho interno antes do retorno em `:191`.

Assim, a segunda interpretação pelo roteador não reproduz o bypass da R2. O uso continua em `apps/web/src/components/auth/LoginForm.tsx:66`, com o resultado validado passado ao roteador.

Demonstração independente, transpilando a função real em memória e resolvendo novamente sua saída contra `https://training.example`, sem rede:

| Entrada | Saída | Origem após a segunda resolução |
| --- | --- | --- |
| `/a/..//example.org` | `/documentos` | `https://training.example` |
| `/.//example.org` | `/documentos` | `https://training.example` |
| `/a/%2e%2e//example.org` | `/documentos` | `https://training.example` |
| `/\example.org` | `/documentos` | `https://training.example` |
| `//example.org` | `/documentos` | `https://training.example` |
| `/documentos` | `/documentos` | `https://training.example` |
| `/chat` | `/chat` | `https://training.example` |
| `/conta/senha?aba=1#form` | `/conta/senha?aba=1#form` | `https://training.example` |
| `/a/../documentos?ok=1` | `/documentos?ok=1` | `https://training.example` |

As regressões em `apps/web/tests/regressao-t030.test.tsx:75` agora cobrem os vetores de normalização da R2 e a origem após a resolução final, além dos caminhos internos legítimos; esses testes passaram na focal desta revisão. A evidência `e2e-r3.txt` registra login real com o vetor normalizado e destino interno. O título desse caso menciona também o vetor com barra invertida, mas o corpo do caso R3 executa especificamente `/a/..//example.org`; o vetor antigo segue coberto no teste unitário. Não atribuo ao caso E2E duas execuções distintas.

## Preservação de F1–F5 e mudanças complementares

| Item | Status | Conferência |
| --- | --- | --- |
| F1 — limite de corpo | Passou | `apps/web/src/app/api/[...path]/route.ts:98` verifica o tamanho declarado e `:241` conta o stream real até o teto; não voltou a bufferizar o corpo inteiro. As duas regressões de 413 passaram |
| F2 — CSRF e saída | Passou | `apps/web/src/api/client.ts:32` mantém recuperação no-store e `:78` a usa antes das mutações autenticadas. `AccountHeader.tsx:26` só conclui em sucesso/401; PublicOnlyShell conserva a prevenção de loop. `ChangePasswordForm.tsx:60` agora recupera CSRF em 403 e informa a necessidade de tentar novamente, sem tratar a sessão como encerrada. A nova regressão 403 e as demais de sessão passaram |
| F3 — Host e encaminhamento | Passou | `route.ts:119` conserva a remoção dos cabeçalhos do cliente e `:135` constrói a autoridade pública da configuração confiável. Destino da conexão continua fixo; regressão de cabeçalhos forjados passou |
| F4 — hop-by-hop | Passou | `route.ts:114`/`:121` filtram tokens de Connection na ida; `:165`/`:172` fazem o mesmo na volta; regressão passou |
| F5 — guarda no build | Passou | `apps/web/package.json:8` mantém prebuild; `scripts/check-openapi.mjs:59` e `:78` comparam OpenAPI/tipos sem substituir os versionados. A regressão de divergência e a conferência de tipos passaram |
| Rewrite alternativo | Passou | `apps/web/next.config.ts:25` não contém mais rewrites; desaparece o caminho alternativo sem as proteções da rota. A regressão que exige ausência de rewrites passou |
| Espera de backpressure | Passou | `route.ts:254` resolve em drain/close/error, removendo os listeners. Conferência estática, sem teste separado de desconexão nesta revisão |
| Cookie, Set-Cookie e resposta SSE | Passou | Preservados os repasses de cookie e de valores Set-Cookie separados; resposta continua incremental por ReadableStream, com pause/resume do upstream. Sem nova prova temporal SSE nesta rodada |

Nenhuma dependência ou versão de lock mudou entre R2 e R3. A carência já conferida permanece aplicável; não houve nova consulta ao registro npm. O segredo descartável usado somente em exportação/testes foi ampliado para acompanhar a validação atual da API; isso não substitui o segredo de produção.

## Resultados e limites

| Verificação | Status | Evidência |
| --- | --- | --- |
| Validador inicial do revisor | Passou | 10 mudanças, 38 tarefas, 48 requisitos na spec viva |
| Focal Vitest do revisor | Falhou | Exit 1; 4 arquivos, 24 passaram, 1 falhou; duração 19,23 s |
| Casos congelados | Passou | 7/7 SHA-256 recalculados conferem com a tarefa e `casos-intactos-r3.txt` |
| Focal Vitest do executor | Passou | `vitest-r3.txt`: 25/25, 4 arquivos; evidência anterior preservada, sem substituir a falha nova |
| Lint do executor | Passou | `lint-r3.txt` registra execução sem erro; relatório R3 informa ausência de avisos |
| Build do executor | Passou | `build-r3.txt`: prebuild de conferência e build Next concluídos |
| Playwright do executor | Passou | `e2e-r3.txt`: 4/4 regressões contra API real e next start; não é repetição dos 13 casos completos da R2 |
| Build, lint completo e Playwright pelo revisor | Não executado | Consultadas as evidências do executor; não repetidos nesta revisão |

Comando único executado em `apps/web`:

```sh
npx vitest run tests/openapi-tipos.test.ts tests/texto-puro.test.tsx tests/conta-componentes.test.tsx tests/regressao-t030.test.tsx
```

Falha observada:

```text
FAIL tests/texto-puro.test.tsx > WEB-TXT-001 — Conteúdo gerado só como texto
  > ESLint proíbe dangerouslySetInnerHTML no código JSX
TestTimeoutError: Test timed out in 5000ms.
tests/texto-puro.test.tsx:25:3
Test Files 1 failed | 3 passed (4)
Tests 1 failed | 24 passed (25)
```

O teste negativo do lint consumiu aproximadamente 14,96 s e foi marcado por exceder o timeout de 5 s. Houve outras tarefas/processos ativos no ambiente compartilhado, mas isso **não comprova a causa** do timeout. Não há evidência nesta execução de que a regra de proibição tenha sido removida; sua configuração não mudou na R3. Ainda assim, a execução efetiva é **Falhou**, não Passou ou Bloqueado.

## Encaminhamento

F1–F6 estão tecnicamente resolvidos no commit revisado. O coordenador deve tratar a nova evidência de timeout pelo fluxo da governança, sem sobrescrever a falha e sem alegar suíte atual integralmente verde; eventual nova execução focal exige plano explícito, sem repetição automática. A revisão seguranca-llm R3 e o aceite final permanecem independentes deste parecer. Não foi concedido G4.
