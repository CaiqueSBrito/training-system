# Relatório R3 — T-031 (correção de R2-F4: polling lento > 3 s)

## 1. Correção de R2-F4

- **Arquivo**: `apps/web/src/components/documents/DocumentsPanel.tsx`.
- **Causa**: o efeito de polling usava `window.setInterval(..., 3000)` chamando `pollController?.abort()` a cada tick, cancelando qualquer `GET /api/documents` cuja resposta ultrapassasse 3 s.
- **Solução**: substituído por agendamento encadeado (`window.setTimeout(..., 3000)` disparado no `finally` após a conclusão do GET anterior). Assim, não há sobreposição de consultas nem cancelamento por tick; o `AbortController` continua abortando exclusivamente no cleanup (desmontagem ou saída do estado ativo).

## 2. Regressão nova e nota sobre limitação do teste SSE

- **Novo arquivo de regressão**: `apps/web/tests/regressao-t031-polling-lento.test.tsx` (2 testes):
  1. Resposta `GET /api/documents` demorando 9 s (atravessando dois intervalos de 3 s) não é abortada nem sobreposta por novo GET, atualiza o estado para `Pronto` ao concluir e encerra o ciclo de polling.
  2. Desmontar `DocumentsPanel` enquanto uma consulta lenta (> 3 s) está em voo aborta o `AbortSignal` da consulta.
- **Precisão sobre `apps/web/tests/regressao-t031-sse-abort.test.tsx:260` (observação da R2)**: o caso congelado/existente com `pull(controller)` prova o parse incremental de fatias fragmentadas (17 bytes, CRLF, UTF-8) e o encerramento imediato no primeiro `event: final`; como `readChatSseStream` cancela o leitor logo após o primeiro `final`, o ramo `controller.error(...)` ao final do `pull` não é alcançado nem comprovado dinamicamente por esse caso. Não se alega execução de erro posterior nesse teste.

## 3. Prova focal única R3

| Verificação | Status | Arquivo | Resultado |
| --- | --- | --- | --- |
| Vitest focal (casos novos e afetados) | Passou | `evidencias/T-031/vitest-focal-r3.txt` | 4 arquivos, 18/18 testes (`regressao-t031-polling-lento` 2/2, `documentos-componentes` 6/6, `regressao-t031-sse-abort` 5/5, `regressao-t031-csrf` 5/5) |
| ESLint (`npm run lint`) | Passou | `evidencias/T-031/lint-r3.txt` | Exit 0 |
| Hashes dos casos (16 anteriores + 1 novo) | Passou | `evidencias/T-031/casos-intactos-r3.txt` | Nenhum caso congelado alterado |
| Validador de governança | Passou | `evidencias/T-031/validador-r3.txt` | `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva` |

Build completo e Playwright E2E não foram repetidos nesta rodada focal (inalterados em relação às evidências R2; nenhum arquivo da T-030, frontmatter ou caso congelado foi editado; sem commit).
