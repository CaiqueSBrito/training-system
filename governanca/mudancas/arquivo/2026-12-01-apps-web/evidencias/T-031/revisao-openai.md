# Revisão independente OpenAI — T-031

Data: 2026-12-02. Autor da implementação: google. Revisor: openai, worker `task_5a977d82717d`, dispatch `ctx_19060a27560c`.

**Veredito: reprovada. Status da revisão técnica: Falhou.** Os testes existentes passam, mas não cobrem os três defeitos abaixo. Este parecer não concede G4.

## Escopo e método

Revisado o commit `62944cd51a1ef9c847af59c404420810eb35a8c0`, seu diff, AGENTS.md, pipeline, papel frontend, delta, T-031, todos os arquivos de evidência da T-031 e os componentes, contratos e casos relacionados. `governanca/mudancas/2026-12-01-apps-web/design.md` não existe; o detalhamento de interface está em `evidencias/T-031/interface.md`. Como o pipeline torna design.md condicional, a ausência isolada não é tratada como defeito de produto.

Os módulos da T-031 e seus seis casos congelados não têm diferenças em relação ao commit alvo. O checkout compartilhado contém alterações de outras tarefas, inclusive em `src/api/client.ts` e nos testes de regressão da T-030; não foram alteradas por esta revisão. As novas execuções locais abaixo são do checkout compartilhado, não de checkout isolado do commit. A análise de integração CSRF também conferiu `client.ts` diretamente no commit alvo.

## Achados obrigatórios

### F1 — P1 — POST de documentos e chat sem CSRF após recarregar/abrir outra aba

Locais: `apps/web/src/components/documents/DocumentsPanel.tsx:178–188` e `apps/web/src/components/chat/ChatPanel.tsx:76–91`.

Ambos usam fetch diretamente e apenas consultam `getCsrfToken()`. Se o token for nulo, enviam o POST sem `X-CSRF-Token`. O token é exclusivamente memória de módulo (`src/api/csrf.ts`); recarregar `/documentos` ou abrir `/chat` em outra aba elimina essa memória, preservando o cookie HttpOnly. `ProtectedShell` só consulta GET `/users/me`; o middleware de recuperação de `client.ts` atua nas mutações feitas pelo cliente, e não nesses fetch diretos. Portanto o usuário com sessão válida consegue abrir a tela, mas enviar arquivo/mensagem resulta em 403 e redirecionamento indevido para entrada como sessão expirada.

O próprio `relatorio.md`, seção 3.2, reconhece a recuperação como pendência futura. Isso impede considerar o envio com CSRF concluído; a função `ensureCsrfToken()` já está disponível no commit revisado. Não é um bypass de CSRF no backend: é falha funcional e ausência do cabeçalho exigido no cliente.

Correção necessária: recuperar/validar o token antes dos dois POSTs, usando a recuperação central já existente, e não emitir mutação sem token. Distinguir indisponibilidade da recuperação de sessão inválida. Propor regressões para upload e chat após reload/aba nova, além do caminho de falha da recuperação, pelo gate aplicável; manter casos congelados intactos.

### F2 — P2 — Sair do chat não cancela a requisição nem a leitura SSE

Locais: `apps/web/src/components/chat/ChatPanel.tsx:31–38,86–91,112–145`; `apps/web/src/api/sse.ts:48–87`.

ChatPanel não tem cleanup de efeito, AbortController ou `signal` no fetch. Navegar para Documentos ou sair da conta durante um turno desmonta o painel, mas mantém a requisição e o leitor em execução até o fechamento/erro da rede. O callback ainda tenta atualizar o componente desmontado; sair da tela não sinaliza desconexão ao servidor e pode conservar trabalho de geração desnecessário. `releaseLock()` só executa quando o loop termina e não cancela o stream.

Correção necessária: controlar o turno ativo com AbortController e abortar no unmount, liberando/cancelando o leitor também nos caminhos de erro; cancelamento intencional não deve virar alerta de falha nem atualizar estado desmontado. Acrescentar regressão aprovada que inicia stream aberto, desmonta e verifica o sinal de abort/cancelamento. Nenhum caso atual verifica esse ciclo de vida.

### F3 — P2 — Evento final não encerra o turno; EOF passa a ser condição adicional

Locais: `apps/web/src/api/sse.ts:69–85,90–94`; `apps/web/src/components/chat/ChatPanel.tsx:112–129`.

Ao receber `event: final`, o parser apenas guarda `finalResponse` e continua aguardando `reader.read()`. A interface só troca progresso por resultado quando a promessa resolve depois de EOF. Um stream que entrega o final válido e permanece aberto mantém o formulário ocupado e oculta o resultado. Se houver erro de transporte após esse final, a exceção descarta a resposta já recebida e o painel oferece Reenviar como se o final não tivesse chegado. Também permite que outro evento final sobrescreva o primeiro.

É divergência de WEB-CHT-001 e da interface §4.1: a substituição deve acontecer ao receber o resultado final único. A API atual normalmente fecha após o final; isso explica a prova feliz, mas não torna EOF requisito do contrato.

Correção necessária: aceitar o primeiro final válido como terminal, retornar o resultado e encerrar a leitura de forma controlada. Propor regressão de final completo sem fechamento imediato e de erro de transporte posterior ao final. O caso congelado atual chama `ctrl.close()` logo após enviar final, ocultando esse problema.

Os três achados decorrem de inspeção estática dos caminhos descritos; não foram executadas reproduções adicionais nem alterados os testes aprovados.

## Conferência dos requisitos e comportamentos

| Critério | Status | Evidência e limite |
| --- | --- | --- |
| WEB-DOC-001 | Falhou | Validação local de extensão, vazio e limite estrito `> 20 * 1024 * 1024` correta; corpo bruto e nome codificado corretos. Estados e motivos simples implementados. Polling de 3 s é desligado por cleanup quando não há pedido ativo e no unmount; caso congelado verifica que não ocorrem novos GETs após pronto. F1 impede o envio no cenário de sessão recuperada. |
| WEB-CHT-001 | Falhou | fetch/SSE, rótulos, final de recusa/fora_de_escopo/insuficiente/erro sem itens e Reenviar manual após interrupção implementados. F1, F2 e F3 impedem aprovação integral. Não existe reconexão automática; o requisito prevê informar falha e permitir reenvio, o que os casos existentes cobrem. |
| WEB-ITM-001 | Passou | Flashcard alterna frente/verso; questão revela correção, alternativa certa e explicação após seleção. Cada card passa seu `item_id` a ItemSources, que consulta `/lineage/items/{id}` e mostra documento, página opcional, seção e trecho de cada citação do item. Adapta o envelope real `{lineage, spans}`; não fabrica fontes. Testes de componente e evidência E2E existente corroboram esse escopo. |
| WEB-TXT-001 | Passou | Conteúdo em filhos textuais React; sem renderizador HTML/Markdown nem dangerouslySetInnerHTML. Nomes, mensagens, itens e fontes permanecem texto; ESLint proíbe as APIs perigosas previstas e os casos XSS passam. |
| WEB-ACS-001, cenários automatizados existentes | Passou | `e2e.txt` registra axe A/AA e largura 360 px nas duas rotas; fonte tem pt-BR, labels, botões nativos, foco visível e regiões de status/erro. Resultado é evidência do executor, não nova execução independente de navegador. |
| WEB-ACS-001, conformidade integral WCAG 2.2 AA | Bloqueado | A prova axe inspeciona Documentos antes de enviar arquivo (lista vazia) e Chat antes de enviar mensagem. Não cobre cards, alternativas, fontes abertas, progresso, erros e lista preenchida, nem comprova navegação manual por teclado/foco em todos esses estados. Falta essa evidência; não se afirma violação específica apenas por ausência de cobertura. |
| Sem mock em produto | Passou | Nenhuma resposta fake, fixture de geração/linhagem ou substituição por dado fixo foi encontrada nos módulos de produto revisados. Interceptações fetch/ReadableStream e route.fulfill ficam nos arquivos de teste, exceção permitida pelo AGENTS.md. |
| Parse de eventos partidos | Passou | Por inspeção, buffer conserva frames incompletos, TextDecoder usa modo incremental, CRLF é normalizado, comentários são ignorados e linhas data são concatenadas. A prova atual envia frames inteiros por chunk; divisão no meio do JSON/UTF-8/CRLF não tem caso dedicado. Não há alegação de teste dinâmico dessa fragmentação. |

A pendência de acessibilidade deve ser resolvida com evidência dos estados ausentes antes de atribuir aprovação integral ao requisito; alterações nos casos exigem o procedimento G3 aplicável.

## Congelamento G3 e evidências

**Passou:** os 13 hashes de `casos-intactos.txt` foram recalculados tanto sobre os arquivos atuais quanto sobre os blobs de `62944cd`, todos iguais: sete casos da T-030 e seis da T-031. Os seis hashes atuais também coincidem com o frontmatter de T-031.

O ajuste de tipo tem autorização registrada na tarefa e em `alteracao-caso-tipo.txt` (`msg_c1e242419ed7`): hash anterior `09e3be7165e3d80933186eeeb2c7bd265b14bcac5b428c5a0e54b942a30596c0`, atual `1d9699efdea4e025e9fdc5409eabd046f3cf44c561b4c48043f0dc051a276f98`. O diff acrescenta a guarda expect(req).toBeDefined() e a asserção de não nulidade `req!.url`, preservando a asserção de URL. Não foi identificada alteração funcional indevida dos casos congelados.

`g3-falhando.txt` preserva a falha anterior à implementação. `e2e.txt` registra 5/5; o relatório declara uma tentativa anterior com falha de fechamento por colisão de diretório e a execução posterior com diretório isolado. Logo, não se interpreta esse arquivo como prova de ausência de tentativas anteriores. O cenário XSS do navegador intercepta a resposta dentro do teste e o reenvio intercepta uma falha de rede; são provas de UI permitidas, não chamadas reais de geração nesses trechos. O fluxo de geração principal usa a API/worker reais conforme roteiro inspecionado.

## Comandos nesta revisão

| Verificação | Status | Resultado |
| --- | --- | --- |
| `uv run validar-governanca`, início da sessão | Passou | Exit 0: 10 mudanças, 38 tarefas, 48 requisitos na spec viva. |
| `npm run lint`, uma execução | Passou | Exit 0; sem erros/avisos emitidos. |
| `npm test`, uma execução | Passou | Exit 0; 6 arquivos, 40 testes, duração 7,18 s; início informado pelo Vitest 01:52:50. |
| Conferência SHA-256 | Passou | 13/13 arquivos coincidem no trabalho e no commit alvo; 6/6 da T-031 coincidem com o gate. |
| Build independente | Não executado | Fora dos comandos autorizados nesta revisão; `build.txt` do executor registra build e guarda OpenAPI aprovados. |
| Nova execução E2E/navegador | Não executado | Revisão limitada a leitura, lint e npm test; examinados roteiro, casos e evidência existente. |

Somente este arquivo foi escrito pela revisão. Nenhum código, teste, frontmatter, dependência ou arquivo de outro worker foi editado; nenhum commit, push ou deploy foi realizado. Cabe ao executor corrigir F1–F3, propor os casos adicionais e complementar a prova de acessibilidade; depois, nova revisão de outro provedor e gate G4 pelo fluxo vigente.
