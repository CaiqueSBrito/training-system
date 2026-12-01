# Diagnóstico do `conteudo_insuficiente` da real-r2

Conclusão: **não é ausência de autorização no caminho do worker**. A reprodução
real de worker + Postgres + Qdrant + SafeRetriever passou offline. O mecanismo
compatível com os registros históricos é **(c), corte do candidato pelo reranker
no modo consulta**; a evidência histórica permite essa inferência pelo fluxo,
mas não recuperar a nota/consultas exatas, descartadas junto com o banco. Não se
atribui o corte, sem esses dados, ao tamanho ou a uma pergunta fora do documento.
Nenhuma nova chamada real foi feita neste diagnóstico.

## Evidência histórica e hipóteses

| Hipótese | Resultado e fundamento |
| --- | --- |
| (a) Falta index_ack/publish_ready/decisão efetiva no worker | **Descartada para o caminho reproduzido**, com Postgres/Qdrant/worker/SafeRetriever reais: reserva ready, allowed=true, decisão revision=2, recibo e payload na mesma decisão/revisão, um resultado ao dono e zero ao outro. Historicamente, o carregamento de pesos do BGE em `real-r2/chat.stderr.txt`, durante E6, mostra que existia candidato autorizado antes do reranking: a chamada `.score()` só ocorre com `candidates` não vazio, depois de `authorize_points`. Assim não há evidência de autorização ausente naquela execução. |
| (b) Mensagem pede gerar_mais ou assunto inexistente | **Descartada**. O comando preservado pedia “Crie um flashcard sobre a função da membrana celular.”; o documento contém exatamente essa função. A mensagem “gerar mais itens” vem do texto genérico da resposta em `chat.py:378`, não da classificação recebida. E4 executou no histórico; gerar_mais não executa novo E4 e, numa sessão nova sem continuação, falha antes dele (`chat.py:352–369`). Fora_de_escopo também retorna antes de E4. |
| (c) Reranker corta o único candidato | **Diagnóstico sustentado por eliminação do fluxo, com limite explícito**. E6 executou BGE real (pesos carregados; duração 6,27 s), não houve erro e contexto ficou None. Em consulta, candidato só sobrevive com score estritamente maior que 0,48544316837251245 (`service.py:253`). A sandbox continha um único chunk/ponto; worker já havia encerrado e o roteiro só fazia SELECTs, sem ator de revogação entre E6 e E7. Sob essa estabilidade, a explicação compatível é o score não superar o cutoff. Reprodução controlada confirmou exatamente esse ramo. A nota e as consultas reescritas de real-r2 **não foram capturadas**: não se inventa valor, nem se afirma que 252 bytes por si são insuficientes. |
| (d) Outro: mínimo de tamanho, continuação, erro de modelo/infra, revogação | Nenhum mínimo de bytes/tokens elimina esse documento em E5–E7. O mesmo conteúdo forma contexto com score alto e em cobertura. Histórico sem errors, exit 0 e E4/E6 presentes afasta erro/continuação. E7 revalida a autorização; em sistema concorrente poderia retirar candidatos, mas o roteiro descartável não tinha escritor/revogador após o worker. Falta de plano/score persistidos é limitação do roteiro, não evidência de um defeito novo no produto. |

O modelo BGE só é carregado em `_predict` (`reranker.py:38–52`), chamado por
`LocalReranker.score`; o construtor apenas valida o manifesto. A CLI não tem
outro modelo local de pesos: geração/classificação usam APIs, e Docling rodou no
processo separado do worker. Por isso o carregamento no stderr do chat é evidência
de candidato não vazio, além da simples duração de E6.

## Reprodução offline

Arquivo novo: `apps/worker/tests/test_worker_chat_diagnostico.py`.

- Mesmo conteúdo de 252 bytes e nome `membrana.md` do roteiro real.
- Job do worker real, sem substituir ingest_document, Docling, chunker, protocolo,
  repositório, publicação, Qdrant, SafeRetriever ou RetrievalService.
- Somente embeddings/juiz externos e reranker substituídos por dublês de teste.
  Classification/SearchPlan são entradas tipadas explícitas do teste de domínio,
  não se simula chamada ao classificador/pedagogo nem se afirma reproduzir o plano
  histórico. Nenhum Gemini/OpenRouter/BGE real foi chamado.
- Postgres descartável e Qdrant descartável reais; recursos removidos por finally.

Resultado final: **Passou**, `1 passed in 3.03s`, saída em
`diagnostico-chat-offline-pytest-r2.txt`, observações em
`diagnostico-chat-offline.json`.

| Entrada do reranker de teste | Candidatos autorizados | Contexto | Selecionados |
| --- | ---: | --- | ---: |
| 0,9 (> cutoff) | 1 | presente | 1 |
| exatamente cutoff | 1 | ausente | 0 |
| 0,1 (< cutoff) | 1 | ausente | 0 |
| cobertura canônica, com dublê de score 0,1 que não é chamado | 1 | presente | 1 |

Antes disso, a primeira execução do teste novo falhou por acesso a atributo
privado inexistente no cliente Qdrant. Corrigido o teste não congelado para usar
sua fixture pública qdrant_url; saída inicial preservada em
`diagnostico-chat-offline-pytest.txt`. Nenhum produto foi alterado para acomodá-lo.

A execução offline prova que o conteúdo não fica invisível ao SafeRetriever e
que “1 chunk e 1 ponto” não garante seleção temática: existem barreiras distintas
(autorização, relevância e contexto). O score controlado prova a causalidade do
ramo do código; não é apresentado como a pontuação histórica do BGE real.

## Correção limitada ao roteiro

`apps/worker/tests/run_worker_real.py` agora pede explicitamente **um flashcard em
modo cobertura do documento inteiro**, porque a prova da T-028 precisa verificar
que o material pronto entra no chat do dono, sem misturar esse objetivo com a
relevância temática calibrada da T-018. O conteúdo, o produto e o cutoff não foram
alterados. A mesma regra de autorização continua obrigatória em cobertura.
O teste offline confirma que o conteúdo chega ao contexto por esse modo.

O roteiro também preserva, antes da limpeza, `chat-registros.json` (turno,
classificação/modo, plano, candidatos/scores/seleção) e `autorizacao.json`
(reserva/decisão/ack). Isso permitirá separar diretamente as hipóteses em uma
futura prova autorizada. Sem esses registros históricos, não é possível recuperar
as consultas da real-r2 nem medir novamente o score delas sem inventá-las.

**Nova prova real: Não executado**, conforme ordem. Suíte/focal/real-r2 anteriores
não foram substituídas nem declaradas verdes. Quatro casos congelados intactos.
