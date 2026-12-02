# T-038 — revisão anthropic (somente leitura)

- Revisor: anthropic (Claude Code, worker Orca `task_a5d8a312ff24`, dispatch `ctx_b5e3f053a3af`)
- Autor: openai (`rag-backend`)
- Data: 2026-12-02
- Commit revisado: **`81eefab`** (`feat(retrieval): acrescenta vizinhos da mesma seção canônica ao contexto`, `Refs: T-038`). O despacho citava `212d943`, que é o commit da revisão da T-037 e não toca `packages/retrieval`. Os hashes de `service.py`, README e dos quatro arquivos de teste na árvore atual batem com `snapshot-prefixo.json` e `artefatos-prefixo-sha256.txt`. Também batem com `casos_aprovados` da T-038 nos três casos novos e com o SHA novo de `alteracao-caso.txt` para `test_retrieval.py`. `calibration/bge-v1.json` não mudou desde `172e30c`.
- Lidos: `AGENTS.md`, `delta.md` (RAG-REC-005), `tarefas/T-038.md`, `tarefas/T-036.md`, `evidencias/T-038/`, `packages/retrieval` (diff de `81eefab` e `service.py` completo no fluxo E5–E7).

## Veredito

**Aprovado com ressalvas** para RAG-REC-005 no código e nos testes. Uma ressalva de severidade média (R1) precisa de decisão humana no G4. RAG-REC-001 (RAGAS) continua **Bloqueado**: o veredito não cobre melhora de recall e não desbloqueia a T-036.

## Execução do revisor

| Verificação | Status | Detalhe |
| --- | --- | --- |
| `uv run pytest packages/retrieval -q` (uma execução, árvore atual = `81eefab` em `packages/retrieval`) | **Passou** | `20 passed in 30.98s` |
| RAGAS | **Não executado** | Por ordem expressa do despacho |
| `uv run validar-governanca` | **Não executado** | Revisão somente leitura; o validador do autor está em `validador-prefixo.txt` |

## Itens conferidos

| Item | Resultado | Onde |
| --- | --- | --- |
| Só em consulta, depois do corte calibrado | Conferido | `_expand_neighbors` só é chamado com `mode is CONSULTA`, depois de `eligible` (`s > cutoff`), top-N e revalidação. `cutoff` não muda e é gravado igual no `RetrievalRunRecord`. |
| Mesma versão | Conferido | `row['document_version_id']==seed.document_version_id`. O caso de rejeição exercita a fronteira de versão: o último chunk de Membrana da v1 inclui o trecho de Energia e é o último da versão, então o vizinho seguinte na lista é o primeiro chunk da v2. |
| Seção canônica igual ou prefixo, por componentes, sem irmã | Conferido | Compara fatias de listas (`path[:len(seed)]==seed` ou o inverso), sem prefixo de string. Uma irmã com o mesmo pai (`[A,B]` × `[A,C]`) falha nos dois sentidos. Testes: pai→filho e filho→pai com os offsets reais 1252–1852/1852–1946 do documento do EVAL-RES-004; irmã excluída. Ver R2 para os caminhos curtos. |
| Adjacência real, sem pular | Conferido | Posições em `full_rows`, que inclui os chunks usados, revogados e sinalizados. O vizinho bloqueado ocupa a posição e não é trocado por um chunk distante. Com `section_prefix`, `_resolve` já garante uma única sequência contígua, então filtrar o escopo não cria adjacências falsas. |
| Barreira de autorização do dono | Conferido | `scroll` no Qdrant com `_filter(owner_id, scope, …)` (dono, versões do escopo, `embedding_key`, `injection_flagged=False`), depois `authorize_points` (PG, revisão, ack, hash de entrada). O texto vem do PG. O caso com `input_sha256` adulterado no Qdrant real prova a rejeição. |
| Orçamento | Conferido, com ressalva R1 | `_fits_context` aplica `count_tokens` (`utf8-4-v1`) ao JSON do `NumberedContext` completo. Os vizinhos só ocupam o espaço que sobra. Os casos `exact`, `too_small` e `item_limit` passam. |
| Limite de itens | Conferido | Retorna cedo se `len(selected)>=top_n` e para ao atingir `top_n`. Um salto, sem recursão. |
| Sem duplicar | Conferido | Exclui `selected_ids`, `used` e os vizinhos já indicados. Na fusão de `candidates`, `known` evita duplicar no registro. Na continuação, os vizinhos passam a `used`. |
| Modo cobertura | Conferido | Nenhum caminho novo em cobertura: sem expansão, sem orçamento, e o algoritmo canônico fica intacto. Só houve a refatoração neutra de `_context`. |
| Citações exatas | Conferido | `ContextChunk` com o texto integral do PG, `ref` sequencial `C1…`, página e `section_path` do registro. O caso de citações compara texto, página e caminho por igualdade. |
| Pares no span E7 | Conferido | `training.neighbor_sources` (JSON `{chunk_id, seed_chunk_id}`), `neighbor_chunk_ids`, `neighbor_seed_ids`, `context_token_budget`, `context_tokens` e `retrieval_run_id`. O teste com o exportador OTel em memória confere os pares exatos e a correlação com a execução. |
| Alteração do caso congelado (`test_retrieval.py`, dona T-018) | Mínima e justificada | A asserção antiga exigia que todo selecionado ficasse acima do corte, o que é incompatível por definição com RAG-REC-005. A nova versão mantém `cutoff==manifest` e os passos de calibração. Ela exige que todo selecionado sem origem de vizinhança fique acima do corte e que todo vizinho tenha uma semente acima do corte, com origem lida do span e não inferida pelo score, o que é tão forte quanto antes ou mais. Nenhum outro caso mudou. Autorização, diff e hashes estão em `alteracao-caso.txt`. |
| As 2 falhas da suíte | Bem explicadas | (1) `test_real_cpu_crossencoder_calibration_separate_dataset`: a asserção antiga, como acima. O traceback em `pytest-prefixo.txt` mostra a linha 242. (2) Caso de irmã: um `IndexError` mostra que a fixture não tinha sucessor, porque o último chunk de Membrana já continha Energia e o fim do documento. Foi corrigida com duas subseções longas e o arquivo corrigido é o do hash aprovado. Os dois focais passaram (`pytest-prefixo-focais.txt`). A suíte integral não foi relançada pelo autor. Esta revisão a rodou uma vez: **Passou, 20/20**. |
| Status exatos | Conferido | O RAGAS está **Bloqueado** (HTTP 402 `openrouter_key_limit`) sem disfarce. `comparacao.json` é declarado diagnóstico do worker, não relatório do runner. O texto não afirma melhora de recall. |

## Ressalvas

**R1 — média, decisão humana no G4: o orçamento também corta selecionados acima do corte.** Antes da expansão, `_expand_neighbors` filtra os seeds com `_fits_context`. Um selecionado acima do corte que não cabe nas 8192 estimadas sai do contexto, e um seed maior sai enquanto um menor depois dele entra. Se nenhum couber, `context=None` (caso `too_small`, que exige isso). RAG-REC-005 pede para acrescentar vizinhos "até o orçamento". Nem o delta nem a spec viva definem um orçamento que limite os selecionados. Isso é mudança de comportamento da seleção fora do texto do requisito, embora esteja documentada no README e em `resultado.md` e tenha caso aprovado por delegação. Com os padrões (`max_tokens=1500` do chunker, `top_n=5`), cinco chunks grandes mais a sobrecarga do JSON podem passar de 8192, então o efeito pode aparecer em produção com documentos de chunks longos. Opções: (a) registrar no delta o orçamento sobre o contexto inteiro, como MODIFICA ou cenário novo; (b) aplicar o orçamento só aos vizinhos e manter os seeds intactos, como era antes da T-038.

**R2 — baixa: caminhos curtos ampliam o "prefixo".** `[]` é prefixo de qualquer caminho, e um caminho só com o H1 (`[X]`) é prefixo de todas as subseções de `X`. Assim, um seed de preâmbulo ou de introdução do H1 aceita como vizinho o primeiro chunk de qualquer subseção seguinte, e vice-versa. Isso segue a letra do delta ("um prefixo do outro"), fica limitado a um salto e ao item imediato, e não abre irmãs. Ainda assim, nenhum caso cobre `[]` ou o H1 sozinho. Convém confirmar a intenção ou cobrir com um caso.

**R3 — baixa: a ordem de `RetrievalRunRecord.candidates` mudou.** Agora os selecionados vêm primeiro, na ordem do contexto, e depois os demais. Com isso, `run.selected` (propriedade do contrato) segue a ordem do contexto, e `training_lineage/chat.py:114` persiste `candidate_ids` nessa ordem nova. Não encontrei consumidor que dependa da ordem antiga e a mudança é coerente, mas ela altera um registro de linhagem e não está declarada em `resultado.md`.

**R4 — nit: o caso de irmã não tem controle positivo.** `test_RAG_REC_005_sibling_with_common_parent_is_excluded` não exige que o vizinho anterior da mesma seção tenha entrado, então passaria mesmo com a expansão desligada. Os demais casos cobrem a expansão positiva, por isso fica só como nota.

**R5 — informativa: falta evidência real de que o complemento entra.** Os seis spans E7 reais em `e7-vizinhos.jsonl` são da primeira entrega, com a regra de caminho idêntico, e todos têm a lista de vizinhos vazia. Nenhuma execução real com a regra de prefixo mostra o complemento 1852–1946 entrando. Só há o caso com offsets reais e o reranker como dublê. O efeito sobre o EVAL-RES-004 depende da nova comparação RAGAS, que está bloqueada pelo limite da chave OpenRouter e precisa de nova autorização de execução.

## Pendências

- Humano: decidir R1, aumentar o limite da chave OpenRouter e autorizar a comparação RAGAS única que fecha RAG-REC-001 e a T-036.
- Não houve edição fora deste arquivo.
