# T-038 — vizinhos imediatos em consulta

## Correção das ressalvas Anthropic — dispatch ctx_8e5fe6db319f

**Suíte atual: Passou — 39 passed in 31.95s**, em `pytest-ressalvas.txt`, uma única execução de `uv run pytest packages/retrieval -q`. **Validador final: Passou**, em `validador-ressalvas-final.txt`, após atualização dos hashes canônicos pelo coordenador (confirmação `msg_3cc23acdf4e0`). A primeira falha, somente pelos hashes antigos de dois casos aprovados alterados sob autorização deste despacho, permanece preservada em `validador-ressalvas.txt`. **RAGAS: Bloqueado**, sem nova execução por ordem expressa. Nenhum commit executado por este worker; o coordenador informou ter atualizado e commitado os hashes canônicos.

- **R1:** o orçamento só limita a inclusão de vizinhos. Todos os selecionados revalidados pelo score são mantidos, na ordem original, mesmo que um ou o conjunto já ultrapasse o orçamento. Nessa situação nenhum vizinho entra, preservando o comportamento anterior à T-038. O caso `too_small` agora exige o selecionado integral em vez de contexto vazio. Dois novos casos mantêm múltiplos selecionados quando nenhum cabe ou quando apenas o primeiro caberia.
- **R2:** a relação de caminhos exige ambos não vazios, a mesma raiz textual não vazia e igualdade/prefixo por componentes. Caminhos vazios ou com raiz em branco não são curingas. H1 isolado continua válido somente para a própria raiz/descendentes (preservando o caso real EVAL-RES-004), nunca outra raiz; seções irmãs e prefixos de string continuam excluídos. Dezesseis combinações novas cobrem essas relações.
- **R3:** `RetrievalRunRecord.candidates` volta a preservar a ordem de E5: RRF em consulta, leitura canônica em cobertura. Vizinhos fora da busca original são acrescentados uma única vez ao fim, na ordem de descoberta. Alterar a seleção não move candidatos para a frente. A ordem de apresentação segue o contexto, com selecionados antes dos vizinhos; `run.selected` segue a ordem dos candidatos. Caso novo confere a estabilidade ao inverter os scores de sementes sem mudar a busca.
- **R4:** o caso de seção irmã exige agora o controle positivo: a semente permanece e o vizinho anterior da mesma seção entra, enquanto o sucessor irmão fica de fora.

Casos escritos/ajustados antes da implementação desta correção, sem execução intermediária da suíte. As alterações atingem somente os testes próprios da T-038 e o arquivo novo `test_vizinhos_ressalvas.py`; o caso congelado da T-018 em `test_retrieval.py` permanece intacto nesta rodada. `alteracoes-casos-ressalvas.txt` registra autorização, caminho, tarefa dona, diff e hashes antigos/novos. `snapshot-ressalvas-antes.json` e `snapshot-ressalvas.json` registram as versões da rodada. O README foi alinhado à correção; nenhum contrato, pacote lineage, calibração, modelo, dataset, limiar ou runner foi alterado.

As seções seguintes preservam os resultados e decisões anteriores. Em particular, o diagnóstico histórico que descrevia descarte de selecionados pelo orçamento foi substituído por R1 acima; não descreve mais o comportamento atual. R5 permanece pendente: os testes de integração e o BGE CPU aprovados não substituem a comparação RAGAS real, ainda dependente do limite OpenRouter e de nova autorização. Revisão independente e G4 continuam pendentes.


## Atualização — caminhos canônicos por prefixo (dispatch ctx_d2f49364247c)

**Casos de prefixo e irmã: Passou. Suíte integral desta retomada: Falhou (histórico preservado); complemento focal: Passou. RAGAS: Bloqueado**, sem nova execução nesta retomada, conforme ordem expressa.

O delta revisado autoriza caminhos iguais ou um prefixo do outro por componentes completos, nos dois sentidos, sempre na mesma versão. Compartilhar apenas um ancestral não libera seções irmãs. `_expand_neighbors` passou a aplicar essa relação; autorização, orçamento, deduplicação, ordem dos selecionados e corte calibrado permanecem iguais. README atualizado.

Os casos novos foram escritos em `packages/retrieval/tests/test_vizinhos_prefixo.py` antes da alteração de produto. Dois casos exercitam pai → filho e filho → pai usando os offsets reais 1252–1852 e 1852–1946 do documento de referência; ambos **Passou** na suíte. O terceiro verifica seções irmãs com o mesmo pai. PostgreSQL/Qdrant descartáveis, parser, juiz de injeção e barreira de autorização reais; somente embedding/reranker são dublês nesses casos.

A única execução integral `uv run pytest packages/retrieval -q` terminou **Falhou — 18 passed, 2 failed em 28.83s**, preservada em `pytest-prefixo.txt`:

- `test_real_cpu_crossencoder_calibration_separate_dataset`: a asserção antiga exigia todos os selecionados acima do corte, incompatível com a inclusão de vizinhos abaixo dele.
- Caso novo de irmã: **Falhou** por fixture insuficiente; o último chunk já continha o fim do documento e não havia sucessor. Corrigido com duas subseções longas que produzem chunks adjacentes separados.

Autorização explícita do coordenador `msg_e9da2bf82ce5` (resposta a `msg_cf4918d93c57`), por delegação do humano, permitiu ajustar somente a asserção do caso antigo e rodar somente os dois focais. A captura OpenTelemetry real em memória permite exigir que cada selecionado fora dos pares de vizinhança tenha score acima do corte e que cada vizinho tenha origem em um selecionado acima do corte. A calibração e os demais casos do arquivo permaneceram intactos. Caminho, tarefa dona **T-018**, autorização, diff e hashes SHA-256 antigo/novo estão em `alteracao-caso.txt`.

Comando complementar autorizado:

```bash
uv run pytest packages/retrieval/tests/test_retrieval.py::test_real_cpu_crossencoder_calibration_separate_dataset packages/retrieval/tests/test_vizinhos_prefixo.py::test_RAG_REC_005_sibling_with_common_parent_is_excluded -q
```

Resultado **Passou — 2 passed in 13.39s**, em `pytest-prefixo-focais.txt`. A suíte integral **não** foi repetida e sua falha histórica não foi convertida em aprovação integral. `uv run validar-governanca`: **Passou**, em `validador-prefixo.txt`; `git diff --check -- packages/retrieval`: **Passou**.

O impedimento semântico identificado na primeira entrega foi resolvido pela nova decisão do delta e comprovado nos dois sentidos pelos testes. Não se afirma melhora de recall RAGAS: o limite OpenRouter continua pendente do humano e nenhuma avaliação foi executada nesta retomada. Não houve commit nem alteração de contratos, lineage, evals, dataset, juiz ou limiares. Revisão independente e G4 continuam pendentes.

`snapshot-prefixo.json` e `artefatos-prefixo-sha256.txt` descrevem esta versão. `snapshot.json` e a seção abaixo preservam o histórico da primeira entrega, incluindo seu diagnóstico e suas pendências à época; a decisão semântica pendente naquele momento já foi atendida nesta atualização.

**Primeira entrega — RAG-REC-005 (testes): Passou. Comparação RAGAS: Bloqueado.** A prova de qualidade e o desbloqueio da T-036 não foram concluídos. Nenhum commit, alteração de contrato, dataset, juiz, limiar, corte ou arquivo de evals foi feito.

## Implementação e casos primeiro

- `packages/retrieval/tests/test_vizinhos_subsecao.py`: os três cenários foram escritos antes do produto. A primeira execução teve **4 falhas e 1 aprovação** (`pytest-red.txt`): inclusão/citação/ordem/deduplicação; exclusão de outra seção/versão e payload não autorizado; orçamento exato, insuficiente e limite de chunks. PostgreSQL e Qdrant descartáveis reais, parser e juiz de injeção reais; somente embedding e reranker são dublês no teste.
- `test_vizinhos_observabilidade.py`: caso adicional escrito antes da instrumentação; primeira execução **Falhou** por atributo ausente (`pytest-telemetry-red.txt`). Usa provider/exporter OpenTelemetry reais em memória e verifica os pares exatos de origem.
- Prova final `uv run pytest packages/retrieval -q`: **Passou**, **17 passed in 24.79s**, em `pytest.txt`. Inclui os casos anteriores intactos, cobertura e cross-encoder CPU real calibrado.
- `uv run validar-governanca`: **Passou**, saída em `validador.txt`. `git diff --check -- packages/retrieval`: **Passou**.

Em consulta, E7 preserva a ordem dos selecionados pelo reranker e acrescenta os vizinhos anterior/seguinte desses selecionados, em um único salto, sem recursão, dentro de `top_n` e do orçamento. A adjacência usa a ordem de leitura dos metadados PG antes de excluir usados/revogados; exige versão e `section_path` idênticos, sem pular chunks intermediários. Uma consulta Qdrant específica encontra vizinhos mesmo fora dos candidatos iniciais e a mesma barreira `authorize_points`/`authorize_candidates` valida payload, revisão, decisão, entrada de embedding e ack; o texto vem do PG. Referências continuam sequenciais e o texto é integral, sem recorte de citações. A cobertura mantém seu algoritmo canônico e não aplica expansão nem orçamento novo.

`RetrievalSettings.context_token_budget=8192` é configurável e usa o estimador já existente `utf8-4-v1` (`ceil(bytes UTF-8/4)`) sobre o JSON do contexto completo, incluindo metadados/referências. Isso é estimativa, **não** contagem exata do tokenizer Gemini nem orçamento do prompt completo de geração. Selecionados que não cabem são omitidos sem mudar sua ordem relativa; vizinhos só ocupam espaço restante. O limite de itens gerados continua `count` (1–20), com quotas somando o mesmo total. Nenhuma dependência nova.

## Origem dos vizinhos e limite do contrato

Decisão do coordenador `msg_67f3cd19062b` em resposta a `msg_0a235118fada`: seguir no contrato atual e registrar pares exatos no span E7 e nesta evidência (texto literal em `comando.txt`).

O `RetrievalRunRecord` mantém os scores reais, o corte e a seleção; vizinhos fora dos candidatos iniciais entram no registro sem score de reranking. **Não existe campo explícito de origem nesse contrato**: inferência por score abaixo do corte/ausente não distingue todos os casos, como um vizinho acima do corte que ficou fora do top-N e depois coube no orçamento. Não se alega persistência desse motivo no Postgres.

O span E7 registra `training.neighbor_sources` (JSON com `{chunk_id, seed_chunk_id}`), `training.neighbor_chunk_ids`, `training.neighbor_seed_ids`, orçamento/consumo e `training.retrieval_run_id`. A coleta real local está em `e7-vizinhos.jsonl`, correlacionada por execução. Nas **seis consultas reais, a lista de vizinhos incluídos foi vazia em todas elas**; não há IDs positivos a inventar. O caso de telemetria aprovado verifica pares positivos com armazenamento real. O coletor `trace_setup/sitecustomize.py` apenas exporta atributos permitidos do OpenTelemetry em arquivo, sem interceptar modelos, ranking, métricas ou runner; não representa prova de Langfuse remoto.

## Uma tentativa real RAGAS, sem retry

O comando completo e a configuração do coletor estão em `comando.txt`. Foram usados a mesma CLI e as mesmas opções da T-036, alterando o destino:

- backend `retrieval_service`;
- baseline `ragas-run-b647f4ac987c`;
- calibração `ragas-calib-0fd37cd1aae7`;
- dataset `ressalvas-recuperacao-segura-v1` **1.0.1**, SHA-256 `8f0d3582ffca643727089879959982f25c87387b56db93fb2a95f1ce339bae8d`;
- juiz `openrouter/openai/gpt-6.1-sol`, configuração SHA-256 `971ac792457900a8fbb8a8919004be7028e5600c53bf52bb88845194c282f099`;
- cross-encoder `BAAI/bge-reranker-v2-m3`, corte preservado **0.48544316837251245**, artefato `packages/retrieval/calibration/bge-v1.json`;
- sandbox descartável PG/Qdrant do runner, credenciais lidas do `.env`, sem edição de limites ou modelo.

**Resultado: Bloqueado**, exit code **1**. O juiz retornou **HTTP 402**, `openrouter_key_limit`: a requisição pede até **65536 tokens**, enquanto o limite da chave permitia **64919** segundo o provedor. O SDK registra **uma tentativa**. Não foi reduzido `max_tokens`, não houve troca de chave/modelo nem nova execução. O runner saiu pela exceção sanitizada `EvalProviderError` antes de publicar seu relatório; o teardown não reportou erro de limpeza.

`ragas-cli.txt` preserva o diagnóstico com identificadores administrativos removidos. **`comparacao.json` é um registro diagnóstico complementar do worker**, explicitamente identificado como tal; não é um relatório de métricas produzido pelo runner. Não há ID de nova execução RAGAS nem métricas candidatas publicadas. Os seis spans provam que E7 foi alcançado, não que o juiz ou as métricas passaram.

| Métrica | Baseline | Candidato | Delta | Limiar aprovado | Status |
| --- | ---: | --- | --- | --- | --- |
| context_precision_with_reference | 0.9999999999333333 | indisponível | indisponível | média ≥ 0.80; queda ≤ 0.02; piso caso ≥ 0.65 | Bloqueado |
| context_recall | 1.0 | indisponível | indisponível | média ≥ 0.85; queda ≤ 0.02; piso caso ≥ 0.75 | Bloqueado |
| deterministic_provenance_hit_rate | 1.0 | não publicado | indisponível | 1.0 | Bloqueado |
| faithfulness | não se aplica | não se aplica | — | escopo sem geração | Não se aplica |

## Impedimento semântico adicional no caso EVAL-RES-004

A inspeção dos artefatos históricos, **sem nova avaliação**, mostra:

| Chunk | Offsets | ChunkRecord.section_path |
| --- | --- | --- |
| Selecionado na T-036 | 1252–1852 | `["Índices Vetoriais Derivados e Reconciliação"]` |
| Complementar da baseline | 1852–1946 | `["Índices Vetoriais Derivados e Reconciliação", "Autoridade da Linhagem e Reconciliação Idempotente"]` |

O chunk selecionado cruza uma fronteira: seus `span_section_paths` incluem o caminho raiz e a subseção `Autoridade da Linhagem e Reconciliação Idempotente`. O complementar pertence apenas a essa subseção. Portanto, compartilham uma subseção **nos spans canônicos**, porém seus `ChunkRecord.section_path` são diferentes. A regra literal desta tarefa (mesmo `section_path`) não inclui esse complementar; as listas vazias nos seis spans reais são compatíveis com essa restrição. Não se afirma que uma avaliação concluída teria determinado score, pois o juiz foi bloqueado.

Próximo passo requer decisão do coordenador: esclarecer se “mesma subseção” deve significar interseção de spans canônicos exatos, permitindo um chunk misto como origem, e autorizar os respectivos casos/escopo. Repetir a comparação exige resolver o limite OpenRouter **e nova autorização de execução**, pois a tentativa única desta tarefa já foi consumida. Revisão independente Anthropic e G4 continuam pendentes; nenhum aceite foi presumido.

`snapshot.json` registra hashes dos arquivos de implementação/testes, casos antigos, runner e artefatos preservados. Alterações concorrentes de outros workers não foram revertidas nem incorporadas a esta entrega.
