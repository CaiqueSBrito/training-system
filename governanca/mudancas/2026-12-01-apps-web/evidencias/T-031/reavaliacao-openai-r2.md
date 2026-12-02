# Reavaliação independente OpenAI R2 — T-031

Data: 2026-12-02. Implementação: google. Revisor: openai, tarefa Orca `task_3c549169a9a0`, dispatch `ctx_543861a136cb`.

**SHA registrado antes da análise:** `9ff5c943246d7a045ada9614e23edd201c56a25c` (`fix(web): recupera CSRF e encerra o chat no primeiro evento final`). O SHA permaneceu o mesmo na conferência posterior; não há diff local em arquivos rastreados de `apps/web`. Alterações de deploy de outros workers já estavam no checkout e não foram tocadas.

**Veredito: F1–F3 resolvidos; tarefa reprovada por nova regressão de polling (R2-F4).** A evidência de axe dinâmico foi complementada, com os limites descritos abaixo. Não se concede G4 nem se altera a tarefa neste parecer.

## Reavaliação dos achados anteriores

| Achado | Status | Fundamentação |
| --- | --- | --- |
| F1 — CSRF antes dos POSTs | Passou | DocumentsPanel e ChatPanel aguardam `ensureCsrfToken()` e retornam com erro local quando não há token; os POSTs só são construídos com `X-CSRF-Token`. Os novos casos exercitam memória vazia e token recuperado nos dois componentes. |
| Distinção 401/403 | Passou | Nos POSTs, 403 provoca uma única recuperação e no máximo um reenvio; persistência de 403 mantém os dados e informa erro local. Só o ramo 401 limpa CSRF e redireciona por sessão expirada. A listagem também deixou de tratar 403 como logout. Há casos novos de 401 e 403 persistente no chat; o caminho equivalente de upload foi conferido no código. |
| F2 — Cancelamento do chat | Passou | `activeControllerRef`, cleanup de efeito e Nova conversa abortam o turno ativo; fetch recebe signal e o leitor SSE registra abort e chama cancel. Guardas de mounted/aborted impedem progresso, final e erro de atualizarem a UI após cancelamento; finally só libera busy se ainda for o controlador atual. Os testes novos verificam signal e cancel do stream no unmount e em Nova conversa. |
| F3 — Primeiro final sem EOF | Passou | `processFrames` retorna no primeiro final; o loop termina e cancela o leitor sem pedir EOF. Outro final não sobrescreve o primeiro, inclusive quando há frames restantes no mesmo buffer. Falha de cancelamento é absorvida por `cancelReaderSafely`; a resposta já obtida é preservada. O caso de UI deixa o stream aberto, espera o cartão e verifica cancelamento. |

`refreshCsrfToken()` devolve null tanto para indisponibilidade quanto para recuperação não autorizada; os painéis não emitem POST sem token e mostram falha local nesse caso. O redirecionamento citado acima se refere ao 401 recebido no POST, não a uma alegação de que toda falha na recuperação do token provoca navegação.

## R2-F4 — P2 — Polling cancela toda resposta que leve mais de três segundos

**Status: Falhou.** Local: `apps/web/src/components/documents/DocumentsPanel.tsx`, efeito de polling, chamada `pollController?.abort()` dentro de `window.setInterval(..., POLL_INTERVAL_MS)`.

Na R2, a cada tick de 3000 ms, o efeito aborta o GET anterior e inicia outro. Uma sequência perfeitamente possível de GETs que precisem de quatro segundos para responder nunca entrega uma resposta: o primeiro é abortado no tick seguinte, e o mesmo ocorre indefinidamente com todos os demais. As guardas `!controller.signal.aborted` ainda descartam eventual resposta tardia. A lista permanece pendente/processando mesmo depois da ingestão terminar, sem sequer mostrar erro de rede, pois o catch ignora o abort intencional. Isso contraria a atualização de estado de WEB-DOC-001.

O cancelamento no cleanup/unmount é correto; o problema é impor o intervalo entre polls como prazo máximo de cada requisição. O novo teste verifica abort no unmount com um GET permanentemente pendente, mas não verifica uma resposta lenta válida atravessando um tick.

Correção necessária pelo executor: permitir que o GET em voo termine, por exemplo evitando novo poll enquanto houver uma requisição ativa ou agendando o próximo após a conclusão; manter abort ao desmontar e ao encerrar o ciclo. Propor uma regressão determinística com resposta válida demorando mais de 3000 ms, sem modificar casos congelados sem o gate aplicável. O achado é de inspeção estática do agendamento e das guardas; não houve chamada real nem teste adicional desse cenário nesta revisão.

## O que o teste com pull realmente demonstra

Arquivo: `apps/web/tests/regressao-t031-sse-abort.test.tsx:260`.

A alteração de start para pull corrige o problema conceitual original: os bytes deixam de ser descartados por um erro síncrono antes da leitura. O teste chama o `readChatSseStream` real e entrega fatias de 17 bytes; portanto exercita o consumidor, seu buffer, o TextDecoder incremental, CRLF e JSON fragmentado. Confere o progresso e o conteúdo do primeiro final. A prova Vitest R2 registra esse teste como aprovado.

Entretanto, **não demonstra que o consumidor recebeu o erro posterior**: o payload inclui dois finais e só chama `controller.error()` depois de entregar todos os bytes. O código corrigido cancela a origem assim que completa o primeiro final, antes de consumir o restante do payload. O teste não conta a execução de controller.error nem exige que ela ocorra. A preservação do primeiro final é justamente obtida parando a leitura; não é correto descrever esse caso como prova de captura de uma exceção de leitura posterior ao final. Tampouco isola um segundo final completo no mesmo chunk do primeiro.

A proteção no código é coerente: encerra no primeiro final, ignora frames remanescentes e absorve rejeição de reader.cancel. Isso permite encerrar F3 por código mais a prova de final sem EOF, sem atribuir ao último teste cobertura que ele não possui. Recomenda-se tornar o nome/relatório do caso preciso e, se for necessária prova dinâmica do erro de encerramento, usar origem cujo cancel rejeite e verificar retorno do primeiro final e liberação do lock, mediante o procedimento de aprovação de casos.

Foi tentada uma única focal local para instrumentar a fixture existente sem editar arquivos: Node e TypeScript já instalados, extração do helper e do corpo do caso, contadores em pull/error/cancel e uma verificação adicional de cancel rejeitado. **Status: Falhou (harness de diagnóstico)**: a extração do helper encontrou a palavra beforeEach no import e resultou em helper vazio; `ReferenceError: sampleOkResponse is not defined` ocorreu antes de chamar o consumidor. Exit 1; nenhum cenário dessa focal foi executado até o fim e nenhum resultado de produto é inferido dela. A focal não foi repetida e não substitui nem invalida as provas R2 do executor. Não houve suíte global, chamadas pagas ou nova execução de lint/build/E2E pelo revisor.

## Acessibilidade dinâmica e natureza das provas

**Passou no escopo automatizado:** o caso novo `e2e-estudo/acessibilidade-estados-dinamicos.spec.ts` preenche a lista com pronto e recusado, exibe erro de validação, vira flashcard, responde incorretamente à questão, abre fontes e mantém erro de conexão/Reenviar junto dos cards. O helper executa axe com tags WCAG A/AA até 2.2 e verifica ausência de rolagem horizontal em 360 px. `e2e-r2.txt` registra esse caso aprovado, além dos cinco anteriores (6/6, 2,4 min).

Há uma distinção importante na descrição “6/6 reais”: o ambiente tem API/worker reais e o fluxo principal os usa; **o teste novo de estados dinâmicos intercepta documentos, SSE e linhagem com route.fulfill e provoca erro com route.abort**. São fixtures limitadas ao teste, permitidas pelo AGENTS.md, adequadas para auditar os estados visuais; não são prova de geração ou linhagem real nesses estados. O caso XSS anterior também usa interceptação. Não foi encontrado mock novo no produto.

O complemento resolve a falta de axe nos estados dinâmicos especificados. Não contém auditoria manual de teclado/foco, nem axe durante progresso em voo; axe aprovado não é certificação integral WCAG 2.2 AA. **Não executado:** avaliação manual desses aspectos nesta revisão. Não há achado novo de acessibilidade demonstrado pelo código ou pelas provas examinadas, mas a limitação permanece explícita para o aceite de conformidade integral.

## Evidências e congelamento

Foram lidos `relatorio-r2.md`, `lint-r2.txt`, `vitest-r2.txt`, `build-r2.txt`, `e2e-r2.txt`, manifesto de hashes, autorização de alteração de caso, tarefa e os módulos/casos correspondentes no commit registrado.

| Verificação | Status | Evidência |
| --- | --- | --- |
| Lint R2 do executor | Passou | `lint-r2.txt`, sem erros/avisos registrados. |
| Vitest R2 do executor | Passou | `vitest-r2.txt`: 8 arquivos, 51/51 testes, 10 s. Não foi repetido. |
| Build R2 do executor | Passou | `build-r2.txt`: guarda OpenAPI, build e TypeScript concluídos. Não foi repetido. |
| Playwright R2 do executor | Passou | `e2e-r2.txt`: 6/6, com os limites de interceptação acima. Não foi repetido. |
| SHA-256 | Passou | Recalculados os 16 registros de `casos-intactos-r2.txt` sobre arquivos locais e blobs de `9ff5c943246d7a045ada9614e23edd201c56a25c`: 16/16 iguais. |
| Validador nesta sessão | Passou | `uv run validar-governanca`: exit 0, 10 mudanças, 38 tarefas, 48 requisitos na spec viva. |
| Focal adicional do revisor | Falhou | Falha de extração no harness antes de chamar o consumidor; sem repetição e sem conclusão funcional. |

A alteração autorizada `msg_7fcb95ec7cdf` acrescenta setup de CSRF nos dois blocos do caso congelado e cleanup em um deles, preservando as asserções. O hash atual `334f7b8df7e0d29d166fcf5f6984dfdb4c1772955b58466a9e3e67c5ea996376` coincide com a tarefa e o manifesto. O hash intermediário do ajuste de tipo anterior é `1d9699efdea4e025e9fdc5409eabd046f3cf44c561b4c48043f0dc051a276f98`, preservado no registro específico; a entrada histórica da tarefa foi reescrita com o hash atual, portanto não deve ser usada para atribuir esse hash final apenas ao ajuste de tipo.

WEB-CHT-001 passa quanto às correções pedidas; WEB-ITM-001 e WEB-TXT-001 mantêm o parecer anterior, sem alteração nos seus componentes. WEB-ACS-001 tem o complemento automatizado aprovado, sem declaração de auditoria manual integral. WEB-DOC-001 permanece Falhou por R2-F4. Cabe ao executor corrigir a nova regressão, propor a prova focal correspondente e retornar para revisão; cabe ao fluxo de governança registrar os gates. Somente este parecer foi escrito pelo revisor, sem commit e sem edição de produto, testes ou frontmatter.
