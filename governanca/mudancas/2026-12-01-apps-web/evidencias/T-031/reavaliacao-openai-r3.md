# Reavaliação independente OpenAI R3 — T-031

Data: 2026-12-02. Executor: google. Revisor: openai, tarefa Orca `task_eed41dd686c4`, dispatch `ctx_bd54acee6c4c`.

SHA registrado no início: `38245dc03c7cdf499b563dd3d09066a3e3df674b` — `fix(web): aguarda resposta antes de reagendar polling de documentos`.

**Veredito técnico do recorte R3: aprovado. R2-F4: Passou (resolvido).** Nenhum novo achado no diff revisado. Não há concessão de gate, alteração de estado da tarefa ou aceite de conformidade além do escopo comprovado.

## Código e regressões

O efeito de polling de `apps/web/src/components/documents/DocumentsPanel.tsx` substitui o intervalo periódico por timeout encadeado. O próximo GET só pode ser agendado no finally do anterior, depois de sua resolução ou rejeição. Não há mais abort por tick nem duas requisições simultâneas originadas por esse ciclo. O tempo de três segundos passou a ser a espera entre o término de uma consulta e o início da próxima; não limita a duração da resposta.

O cleanup marca o ciclo como inativo, limpa o timeout e aborta a consulta em voo. As guardas de active e signal impedem aplicar resposta ou erro depois do cleanup; finally não agenda novamente se o ciclo foi desativado. Quando a lista retorna apenas estados terminais, a mudança de hasActive dispara esse cleanup e remove o timeout eventualmente criado no finally. O tratamento de erro continua permitindo uma tentativa posterior enquanto houver pedidos ativos.

`apps/web/tests/regressao-t031-polling-lento.test.tsx` cobre diretamente o defeito anterior:

- O primeiro GET retorna pendente. Aos 3000 ms começa um GET cuja promessa fica aberta por mais 6000 ms. Durante esse período, getCount permanece 2 e o signal não é abortado, apesar de atravessar dois antigos ticks. Ao resolver a promessa com pronto, a tela atualiza; avançar mais 9000 ms não gera novo GET.
- O segundo caso mantém um GET em voo por mais 4000 ms após seu início, sem abort nem consulta adicional; desmontar o componente então aborta o signal.

Precisão temporal: o primeiro caso conclui aos 9000 ms desde a montagem, com **6000 ms da consulta em voo**, suficiente para a condição > 3 s. A expressão “GET demorando 9 s” do relatório do executor não descreve exatamente a duração da requisição, mas não altera o resultado da regressão. O dublê de fetch fica restrito ao teste; no caso de unmount verifica-se a propagação do AbortSignal, sem alegar prova real de interrupção de rede pelo dublê.

Os seis testes existentes de documentos, incluídos na focal, também cobrem transições sucessivas pendente/processando/pronto e parada do polling. Isso complementa o caso lento, que termina diretamente em pronto. Não foi necessário executar outra focal: código, casos e prova nova resolvem a dúvida concreta de R2-F4.

## Evidências conferidas

| Verificação | Status | Resultado e origem |
| --- | --- | --- |
| R2-F4 — resposta lenta sem abort ou sobreposição | Passou | Inspeção do diff de DocumentsPanel e dos dois casos novos; `vitest-focal-r3.txt`. |
| Focal R3 do executor | Passou | 4 arquivos, 18/18: polling lento 2, documentos 6, SSE/abort 5, CSRF 5; duração 1,88 s. Não repetida pelo revisor. |
| Lint R3 do executor | Passou | `lint-r3.txt`, sem erros registrados; não repetido. |
| Manifesto SHA-256 R3 | Passou | Recalculados os 17 registros de `casos-intactos-r3.txt` sobre os arquivos locais e os blobs do SHA inicial: 17/17 coincidem em ambos. |
| Validador R3 do executor | Passou | `validador-r3.txt`: governança OK, 10 mudanças, 38 tarefas, 48 requisitos na spec viva. |
| Validador nesta sessão | Passou | `uv run validar-governanca`, exit 0, mesmos totais. |
| Novos testes, build ou E2E pelo revisor | Não executado | Revisão somente de leitura e registro; utilizadas as provas existentes, sem suíte global ou chamada paga. |

O diff de produto deste commit está limitado ao polling de DocumentsPanel. F1–F3 permanecem resolvidos conforme a R2; WEB-DOC-001 deixa de ter o impedimento R2-F4. Mantêm-se os limites já documentados de acessibilidade (axe automatizado não comprova auditoria manual integral) e de SSE: o caso com pull consome fragmentos e encerra no primeiro final, mas não alcança controller.error posterior. `relatorio-r3.md` agora explicita corretamente essa última limitação. Nenhuma falha histórica foi apagada ou reinterpretada como sucesso.

Somente este parecer foi escrito. Nenhum arquivo de produto, teste, frontmatter ou trabalho de outro worker foi alterado; nenhum commit, push, deploy ou gate foi realizado. A revisão técnica de R2-F4 está encerrada, cabendo ao coordenador dar seguimento à governança vigente com os limites de prova preservados.
