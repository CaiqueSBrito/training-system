# T-038 — reavaliação anthropic, rodada 2 (somente leitura)

- Revisor: anthropic (Claude Code, worker Orca `task_cb01a8df2335`, dispatch `ctx_f61645750fb6`)
- Autor: openai (`rag-backend`), dispatch de correção `ctx_8e5fe6db319f`
- Data: 2026-12-02
- Revisado: commit **`7da1002`** (`fix(retrieval): orçamento corta só vizinhos e exige raiz comum`, `Refs: T-038`), mais `d115873` (hashes autorizados em `T-038.md`), contra as ressalvas R1–R4 de `revisao-anthropic.md` (revisão sobre `81eefab`).
- Integridade: na árvore atual, os hashes de `service.py`, do README e dos cinco arquivos de teste batem com `snapshot-ressalvas.json`. Os quatro casos próprios da T-038 batem com `casos_aprovados` em `T-038.md`. `test_retrieval.py` (dona T-018), `bge-v1.json` e `evals/runner_ressalvas.py` estão inalterados. `git diff 81eefab 7da1002` não toca `packages/contracts`, `packages/lineage` nem `evals`.

## Veredito

**Aprovado.** R1–R4 foram corrigidas. R5 (falta de comparação RAGAS real) continua pendente e fora do alcance do código: RAG-REC-001 segue **Bloqueado**, e a T-036 também.

## Execução do revisor

| Verificação | Status | Detalhe |
| --- | --- | --- |
| `uv run pytest packages/retrieval -q` (uma execução, árvore atual) | **Passou** | `39 passed in 122.93s`. O tempo maior que os 31.95s do autor se deve à máquina ou à rede: a contagem é idêntica. |
| RAGAS | **Não executado** | Fora do escopo deste despacho |
| `uv run validar-governanca` | **Não executado** pelo revisor | `validador-ressalvas.txt` registra **Falhou** (hashes antigos de dois casos), corrigido por `d115873`. `validador-ressalvas-final.txt` (não versionado) registra `governança OK`. |

## Ressalvas

| Ressalva | Status | Conferência |
| --- | --- | --- |
| **R1** — o orçamento cortava selecionados | **Corrigida** | `_expand_neighbors` mantém todos os selecionados revalidados (`seeds=list(selected)`), na ordem do reranker. Se eles já não cabem, a função retorna sem vizinhos (`if not seeds or not self._fits_context(seeds)`), igual ao comportamento anterior à T-038. O orçamento passa a valer só para a inclusão de vizinhos, que é a letra de RAG-REC-005. `too_small` agora exige o selecionado inteiro e `context` não nulo. O caso novo `test_budget_never_discards_selected_seeds_for_neighbors` cobre dois cenários, um em que nenhum cabe e outro em que só o primeiro caberia, e confere os dois selecionados, o texto exato, o corte `.5` e as quotas somando `count`. |
| **R2** — `[]` e H1 isolado como curinga | **Corrigida** | `_same_canonical_section` exige os dois caminhos não vazios, a mesma raiz não vazia (`left[0].strip()` e `left[0]==right[0]`) e igualdade ou prefixo por componentes (tuplas). Os 16 casos paramétricos cobrem: vazio; raiz em branco; raízes diferentes; H1 com seus descendentes; prefixo nos dois sentidos; prefixo de string (`Capítulo` × `Capítulo extra`), que falha; irmãs, que falham. O caso real do EVAL-RES-004 (pai e filho com a mesma raiz) continua passando nos dois sentidos. Fica deliberadamente fora um chunk de preâmbulo sem cabeçalho (`[]`), que não ganha vizinhos nem é vizinho. É uma escolha conservadora e está documentada no README. |
| **R3** — a ordem de `candidates` mudou | **Corrigida** | Voltou a ordem de E5: RRF em consulta, leitura canônica em cobertura. Vizinhos fora de E5 entram uma vez no fim, na ordem de descoberta (`known`). A linhagem (`training_lineage/chat.py`) volta a persistir a mesma ordem de antes da T-038. Consequência documentada: `run.selected` segue a ordem dos candidatos, e a ordem de apresentação é a do contexto. O caso novo inverte os scores das sementes e confere a ordem de candidatos idêntica e sem duplicatas. |
| **R4** — o caso de irmã não tinha controle positivo | **Corrigida** | A fixture garante que o anterior tem o mesmo caminho da semente. O teste exige a semente em primeiro, o anterior em `run.selected` e a irmã fora. Com a expansão desligada, ele falharia. |

## Observações (não bloqueiam)

- **Governança dos casos alterados.** Dois casos já aprovados (`test_vizinhos_subsecao.py` e `test_vizinhos_prefixo.py`) mudaram, com os hashes reaprovados "por delegação" (`ctx_8e5fe6db319f`, `d115873`). O validador avisa que "alterar caso aprovado exige o humano". As mudanças são mínimas e decorrem das ressalvas: R1 inverte a expectativa de `too_small` e R4 só acrescenta asserções. Diffs e hashes estão em `alteracoes-casos-ressalvas.txt`. Mesmo assim, a aprovação de casos é gate humano e a reaprovação deve ser confirmada no G4.
- **Evidência não versionada.** `validador-ressalvas-final.txt` ainda não está versionado. Até um commit, a prova de validador verde da rodada é só esse arquivo local.
- **Caso congelado da T-018.** `test_retrieval.py` não mudou nesta rodada. A asserção ajustada na rodada anterior (selecionados sem origem de vizinhança acima do corte, vizinhos com semente acima do corte) continua coerente com R1.
- **R5 continua aberta.** Não há execução real em que o complemento 1852–1946 entre no contexto do EVAL-RES-004 com o BGE. Para isso falta a comparação RAGAS única, que depende do limite da chave OpenRouter e de nova autorização humana.

## Pendências

- Humano: confirmar no G4 a reaprovação dos hashes dos casos alterados, liberar o limite OpenRouter e autorizar a comparação RAGAS que fecha RAG-REC-001 e a T-036.
- Não houve edição fora deste arquivo.
