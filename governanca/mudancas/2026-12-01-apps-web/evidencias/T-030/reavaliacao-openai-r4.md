# Reavaliação final OpenAI R4 — T-030

Data: 2026-12-02. Implementador: google. Revisor: openai.
Commit: `ef49e18ce01d782aa25f7c7753cd2351dd0a2e78`.

**Veredito final técnico da T-030: Aprovado.** F1–F6 continuam resolvidos, o ajuste do prazo foi conferido e os 25 testes da T-030 passaram nesta execução. Nenhum achado de código pendente no escopo revisado.

**Suíte completa da web: Falhou**, por um caso da T-031. **Validador atual: Falhou**, por dependência da T-038. Esta aprovação técnica da T-030 não declara o checkout integralmente verde, não autoriza commit e não constitui G4.

## Conferência da R4

- **Passou — prazo:** `apps/web/vitest.config.ts:19` define `testTimeout: 15_000`, sem desabilitar testes, remover asserções ou adicionar retries. O aumento do prazo está explicitamente autorizado pelo despacho R4 e é compatível com o tempo observado de aproximadamente 14,96 s do subprocesso ESLint na execução anterior. Ele muda o limite de execução do runner, não a exigência de a regra proibir o código inseguro. A causa exata da lentidão anterior continua sem comprovação; a observação de carga concorrente não é tratada como diagnóstico confirmado.
- **Passou — destino da conta:** `apps/web/src/api/client.ts:119` restringe o prefixo permitido a `/conta/senha`, mantendo `/documentos` e `/chat`. `/conta` passa a retornar o fallback `/documentos`, evitando o 404 apontado na revisão de segurança. `apps/web/tests/regressao-t030.test.tsx:97` inclui a rejeição de `/conta`; o caso seguinte preserva `/conta/senha?aba=1#form`.
- **Passou — preservação de F6:** o ajuste apenas restringe a lista de destinos. Mantém as verificações do pathname normalizado, da representação decodificada e da segunda resolução da URL. Os testes com `/a/..//example.org`, `/.//example.org`, codificações e demais entradas externas passaram.
- **Passou — F1–F5:** a R4 não altera proxy, recuperação de CSRF, saída, filtros de cabeçalhos ou guarda de OpenAPI. Mantida a aprovação técnica registrada na R3; os testes correspondentes da T-030 passaram novamente.
- **Passou — casos congelados:** os sete SHA-256 foram recalculados e conferem com os registros da tarefa e `casos-intactos-r4.txt`. A R4 altera apenas o arquivo de regressões adicional, sem alterar esses sete casos.

Os três arquivos de implementação/configuração/testes da R4 conferidos não tinham diferenças locais em relação ao commit informado. Há mudanças concorrentes da T-031 e de outras frentes no checkout, que não foram alteradas ou incorporadas a esta aprovação.

## Execução única solicitada

Executei **uma vez** `npm test` em `apps/web`, sem nova tentativa, alteração de timeout pelo revisor ou seleção posterior de casos para obter sucesso.

```text
Test Files 1 failed | 7 passed (8)
Tests 1 failed | 50 passed (51)
Start at 02:01:18
Duration 5.97s
Exit code 1
```

Os quatro arquivos da T-030 totalizaram **25/25 — Passou**: `openapi-tipos` (4), `texto-puro` (2), `conta-componentes` (8) e `regressao-t030` (11). Em particular, o teste negativo do ESLint não voltou a exceder o prazo nessa execução. A falha histórica da R3 permanece preservada no relatório anterior; não foi reinterpretada como sucesso.

A única falha atual foi:

```text
FAIL tests/regressao-t031-sse-abort.test.tsx
  > Regressão T-031 (F3) — Evento final imediato sem EOF e resistência a erro posterior
  > preserva o primeiro evento final válido mesmo com segundo final ou erro posterior e suporta chunks fragmentados
Error: Erro de transporte após o final
Object.start tests/regressao-t031-sse-abort.test.tsx:279:26
```

Esse arquivo estava não versionado no checkout compartilhado e não integra o commit ef49e18. Registra-se **Falhou**, sem atribuir a causa ao código ou ao próprio caso nesta revisão da T-030. O mesmo caso já aparece falhando em `vitest-r4.txt` do executor, que registra 50/51. Portanto, esse arquivo **não comprova suíte integral verde**, embora os 25 casos da T-030 estejam aprovados em ambas as execuções.

## Governança e demais provas

O validador executado no início retornou **Falhou**:

```text
governanca/mudancas/2026-11-24-pipeline-chat-rag/tarefas/T-038.md:
tarefa concluida depende de T-036, que está bloqueada
governança: 1 erro(s)
```

O erro pertence a outra frente e foi apenas reportado; não alterei tarefas ou seu estado. `validador-r4.txt` contém uma execução anterior **Passou**, preservada como evidência histórica, sem substituir a falha atual. Antes de qualquer commit, o coordenador precisa resolver essa inconsistência e obter validador verde.

Li também a revisão seguranca-llm R3, cujo veredito é **Passou**, sem achados. A R4 restringe o destino apontado como nota funcional nesse parecer e não relaxa os controles de segurança. Build, lint completo e Playwright novos pelo revisor: **Não executado**, pois esta rodada solicitou somente `npm test`; permanecem as provas anteriores com seus escopos e limites.

## Encaminhamento final

A revisão OpenAI da T-030 pode ser encerrada como **Aprovado tecnicamente**, com 25 testes próprios aprovados e nenhuma pendência F1–F6. O coordenador deve tratar a falha da T-031 e a inconsistência T-038/T-036 separadamente, sem declarar a suíte ou a governança atual verdes. Aceite G4 permanece do humano/delegação registrada; nenhum gate, frontmatter ou código foi alterado por este revisor, e nenhum commit foi criado. A única escrita deste worker é este relatório.
