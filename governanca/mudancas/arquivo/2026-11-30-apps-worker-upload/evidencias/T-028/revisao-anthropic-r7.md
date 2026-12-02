# Revisão anthropic da T-028 R7: semântica dos limites integrais

Revisor: anthropic (worker Orca `task_ef9bed17e9c1`, dispatch `ctx_5bf48a6970c3`). Data: 2026-12-02.
Objeto: commit `15a7641` (autor openai/rag-backend, `Refs: T-028`), Alternativa A de `proposta-r4-3.md`, aprovada por google em `revisao-proposta-r4-3-google.md` e adotada por delegação humana (`tarefas/T-028.md`, entrada de 2026-12-02).
Escopo: revisão somente leitura de `apps/worker/src/training_worker/{isolation,jobs}.py`, `apps/worker/tests/test_worker_r7_semantica_limites.py`, a alteração em `apps/worker/tests/test_worker_security_r4.py`, `README.md`, `classificacao-erros.md`, `relatorio-r7.md` e `pytest-r7.txt`. A única alteração feita é este arquivo.

## Veredito

**Aprovado com ressalvas.** Nenhum achado bloqueia. A implementação segue a Alternativa A nos quatro pontos pedidos, e o alinhamento do teste R4 não enfraquece a contenção que ele já provava. As ressalvas abaixo tratam de cobertura e de documentação.

## Conferência da Alternativa A

| Critério | Evidência (`arquivo:linha`) | Status |
| --- | --- | --- |
| Orçamento integral mantido | `isolation.py:62-65` aplica RLIMIT_DATA, RLIMIT_AS, RLIMIT_CPU e RLIMIT_FSIZE no filho, que ainda executa `Ingestor.ingest` inteiro (`isolation.py:162-180`). Nenhum valor padrão mudou. `test_R7_child_keeps_all_resource_limits` lê os quatro limites dentro do filho real. | Passou |
| Prazo como timeout transitório limitado às 8 tentativas | `isolation.py:121-125`: só o `process.is_alive()` depois do `join(wall_seconds)` gera `WallTimeExceeded`. `jobs.py:77-78`: `WallTimeExceeded` é tratado antes de `ResourceRejected`, como `timeout`, retryable. `jobs.py:168-174`: tenta de novo enquanto `attempts+1 < 8` e, depois disso, termina `falhou/indisponibilidade_temporaria`. `TentativasIngestao` (`jobs.py:37-41`) recusa a 8ª tentativa. A lease, o fencing, o backoff e o limite de reenfileiramentos não mudaram. | Passou |
| CPU, memória, FSIZE e morte indeterminada viram `falhou/erro_interno` definitivo | `isolation.py:128-139`: exitcode diferente de 0, pipe vazio, payload que não é dict, payload `resource` e exceções de start/join/IPC (`except Exception`) dão `ResourceRejected`. `jobs.py:79-80` mapeia isso para `_failure('internal')`, com `FALHOU/ERRO_INTERNO` e retryable=False. Nenhum ramo deduz OOM ou CPU a partir do sinal, o que acerta, porque com soft == hard o SIGKILL de CPU não se distingue do de OOM (nota 1 do google). | Passou |
| `arquivo_invalido` só com evidência de conteúdo | A única origem que restou foi `_RECUSAS_PARSE['falha_no_parse']` (`jobs.py:62`) e `FormatoRecusado` da validação. O ramo `resource_limit → recusado/arquivo_invalido` saiu. `test_R7_corrupt_pdf_keeps_specific_content_refusal` passa pelo parser real. | Passou, com a ressalva R7-2 |
| Saneamento | Toda exceção do supervisor sai com `from None` e sem mensagem. O teste confere que `__cause__ is None` e que o texto privado não vaza para a exceção nem para o log. | Passou |
| Teste R4 sem enfraquecer | O diff de `test_worker_security_r4.py` só renomeia `..._are_definitive` para `..._remain_enforced`, com o corpo intacto: `pytest.raises(ResourceRejected)` com filho real nos quatro tipos. `WallTimeExceeded` herda de `ResourceRejected`, então o caso `wall` continua provando o kill. A sondagem de contenção real ficou igual. A única troca de expectativa, de `recusado/arquivo_invalido` para `falhou/erro_interno` em `test_R4_memory_failure_of_model_is_internal`, segue a decisão registrada. O arquivo não é congelado. | Passou |
| Casos congelados | Os sha256 dos quatro casos aprovados batem com `casos-intactos-r7.txt`, conferido nesta revisão com `sha256sum`. O sha do novo `test_worker_r7_semantica_limites.py` é `cbaa948f…0cbcc` e bate com o relatório. | Passou |

## Execução desta revisão

Uma execução, sem chamadas a modelos:

```sh
GEMINI_API_KEY='' OPENROUTER_API_KEY='' HF_HUB_OFFLINE=1 uv run pytest apps/worker/tests/test_worker_r7_semantica_limites.py apps/worker/tests/test_worker_security_r4.py apps/worker/tests/test_worker_classificacao.py -q -p no:cacheprovider
```

Resultado: **Passou**, com `66 passed in 75.44s` e exit 0. É um recorte de `pytest-r7.txt` (126 passed), que não foi reexecutado por completo. `test_worker_r5.py`, `test_worker_documentos.py` e `test_worker_config.py` ficam **Não executado** nesta revisão; eles valem pela evidência do executor.

## Ressalvas (não bloqueantes)

- **R7-1. O esgotamento por timeout não fica provado ponta a ponta.** Em `test_R7_post_parse_deadline_retries_only_until_eighth_attempt` (`test_worker_r7_semantica_limites.py:104-116`), só a tentativa 0 confirma `categoria == 'timeout'`. Nas tentativas de 1 a 7, a reserva deixada pelo kill tende a gerar `IngestionBusy`, ou seja `conflict` retryable. O estado terminal `indisponibilidade_temporaria` pode então vir de Busy e não de um timeout. O código é o mesmo para qualquer categoria retryable, então o comportamento está correto, e o relatório R7 admite essa limitação. Mesmo assim, o nome do teste promete mais do que ele prova. Sugestão para uma próxima rodada: um caso unitário de `execute_request` na tentativa 7 com `WallTimeExceeded`.
- **R7-2. A limitação adjacente da Docling fica aberta.** O `document_timeout=300` da Docling, `PARTIAL_SUCCESS` e exceções ambientais que a Docling encapsula (inclusive uma `MemoryError` engolida sem cadeia) ainda dão `falha_no_parse → recusado/arquivo_invalido`. Um documento válido em máquina lenta ainda pode ser recusado como inválido por esse caminho, que não passa pelo supervisor. A proposta, o README e `classificacao-erros.md` registram isso com franqueza, e corrigir exige autorizar `packages/ingestion`. Não deve ser apresentado como resolvido.
- **R7-3. Ramos de IPC inválido no supervisor sem teste.** O caso `ipc` (`probe` devolve `set`) falha em `json.dumps` dentro do filho e sai pelo ramo `stage internal` do filho. Ele não exercita `isolation.py:131-132` (payload que não é dict), o `except Exception` de `isolation.py:135-137` (por exemplo `recv_bytes` acima de 16 KiB ou JSON inválido), nem o retorno final de `isolation.py:152` (dict sem chave conhecida). Pela leitura do código, os três ramos estão certos e terminam `internal`, mas não há prova executada deles.
- **R7-4. O design não foi atualizado.** `design.md:251` e `design.md:256` ainda descrevem o processo filho como "do parse", e a tabela de classificação (`design.md:130-145`) não tem as linhas do supervisor (`WallTimeExceeded → transitória`, `ResourceRejected → falhou/erro_interno`). Isso repete a nota 2 da revisão google. Hoje só `classificacao-erros.md` e o README registram a semântica. A atualização cabe ao dono do design, por meio da coordenação, antes do aceite.
- **R7-5. Nomenclatura.** `ResourceRejected` passou a significar falha interna de supervisão. O docstring e `classificacao-erros.md` esclarecem isso, mas o nome continua sugerindo recusa. Renomear é opcional e fica fora do escopo mínimo.

## Observação de comportamento (sem achado)

`jobs.py:127-135`: um job que chega com `attempts >= 8` termina `falhou/erro_interno`, enquanto o esgotamento normal termina `indisponibilidade_temporaria`. Esse comportamento já existia antes da R7 e é coerente com o desenho atual. Fica registrado só para quem for ler o runbook.

## Status

| Verificação | Status | Motivo |
| --- | --- | --- |
| Revisão estática da Alternativa A | Passou | Tabela acima |
| Pytest focal da revisão (R7, R4, classificação) | Passou | 66 passed, exit 0 |
| Demais arquivos da focal R7 | Não executado | O despacho permitiu uma execução, restrita aos testes afetados |
| Chamadas a modelos ou rede paga | Não executado | Fora do escopo; credenciais vazias |
| Gates ou aceite | Não se aplica | Esta revisão não aprova gate. O aceite é do humano |
