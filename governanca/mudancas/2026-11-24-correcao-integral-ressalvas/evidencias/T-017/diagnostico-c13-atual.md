# T-017 — Diagnóstico offline do caso C13

Data: 2026-12-02. Autor: openai, papel rag-backend, dispatch `ctx_f81245c71a91`. HEAD observado: `b2fe9cae10bbd60d518f34670ee34bbcfa3ae2b6`; checkout compartilhado com alterações concorrentes. Escopo: leitura e proposta, com escrita somente deste relatório.

## Conclusão contratual

O payload do primeiro upsert de um chunk permitido no fluxo de ingestão durável deve carregar a revisão da decisão efetiva já persistida, seu `decision_event_id` e o `input_sha256`. Não significa criar outra revisão no momento do upsert. A expectativa de ausência de `decision_revision` depois de `ingest()` retornar é contratualmente desatualizada; a proposta mínima é atualizar o caso C13, mediante registro de alteração de caso, preservando o produto.

A spec viva não especifica literalmente esse campo: `governanca/specs/ingestao/spec.md:54-57` (ING-LIN-001) exige linhagem no Postgres; `:9-17` (ING-REC-001/ING-CHK-001) exige idempotência de conteúdo e IDs determinísticos. A ADR-0008 aceita (`docs/adr/0008-linhagem-postgres.md:11-21`) estabelece que Qdrant guarda vetor/payload e Postgres guarda linhagem, sem impor um primeiro payload incompleto.

A exigência específica vem dos contratos aditivos aprovados para implementação da mudança ainda aberta, não de uma spec viva já arquivada: `docs/adr/0015-canonico-decisoes-indice.md:3,13-16` exige decisão completa, projeção reparável por revisão e consulta autoritativa de readiness; `governanca/mudancas/2026-11-24-correcao-integral-ressalvas/contratos.md:18-19,26-33` determina decisão/revisão no payload e ack confirmado. ING-REP-001 (`delta.md:67-70`) exige reparar pontos ausentes ou divergentes, sem exigir que uma ingestão bem-sucedida produza divergência. C13 (`casos.md:32`) já permite provocar a divergência em fixture descartável. Não há conflito identificado com as specs vivas ou com a ADR-0008 aceita; a ADR-0015 conserva seu status de aprovação para implementação, sem inventar aceite final.

## Rastreamento no código

| Requisito ou garantia | Arquivo e linhas | Constatação por leitura |
| --- | --- | --- |
| C13 / ING-REP-001 | `packages/ingestion/tests/test_ressalvas_reconciliacao.py:127-145` | Linha 130 exige ausência de revisão logo após ingestão concluída; linhas 132-141 reconciliam duas vezes; linhas 142-144 removem e reconstroem o ponto, mas só contam pontos no final. |
| ING-AUD-001 / decisão efetiva | `packages/ingestion/src/training_ingestion/protocol.py:180-205` | Recupera decisão persistida ou produz assessment antes de indexar; o upsert referencia essa decisão. |
| Projeção inicial consistente | `packages/ingestion/src/training_ingestion/protocol.py:221-245` | Primeiro upsert passa evento/revisão/hash, verifica projeção, registra ack e somente então publica ready. Retirar os campos quebraria essa verificação. |
| Payload e ID estáveis | `packages/ingestion/src/training_ingestion/indexing.py:145-168` | ID é UUIDv5 do chunk; evento recebido exige revisão inteira positiva e hash; upsert persiste os metadados com confirmação. O método de baixo nível ainda aceita chamada sem evento: isso não altera o contrato do fluxo durável, nem justifica endurecer a API neste diagnóstico. |
| ING-REP-001 / reparo | `packages/ingestion/src/training_ingestion/reconciliation.py:117-150,177-200` | Reconstrói payload com decisão/entrada persistida; verifica igualdade do payload, vetores e dono antes de ack/ready; usa o mesmo ID determinístico. |
| Ack/readiness | `packages/lineage/src/training_lineage/repository.py:535-579,595-601` | Ack exige decisão vigente e geração ativa; readiness exige recibo coerente com decisão/entrada persistidas e job completo. |

A falha já observada não foi reproduzida: `governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/baseline-C13-causa.txt` registra a execução em `f17a7b7`, a asserção na linha 130 e os mesmos argumentos do upsert. `evidencias/T-017/revisao-anthropic-final.md`, achado 1, registra também as ocorrências na suíte e R4 da T-028. Essa referência temporal não atribui a introdução da alteração ao commit `f17a7b7`: o commit não altera o protocolo. A ficha `tarefas/T-017.md:35-36,80-81` já conserva ING-REP-001/EVAL-INT-001 como Falhou e solicita este diagnóstico.

## Proposta mínima de alteração do caso, ainda não aplicada

Manter nome do nó, fixtures reais descartáveis, ingestão, duas reconciliações e remoção/recriação final. Alterar somente o arranjo e as asserções dentro de `test_C13_repairs_projection_twice_and_reuses_point_ids`:

1. Substituir a expectativa da linha 130 por ponto inicial existente e consistente. Obter decisão efetiva e entrada de embedding pelo repositório com o dono/embedding_key da fixture, e comparar evento, revisão e hash exatamente; revisão deve ser positiva. Guardar o ID inicial e exigir que seja igual ao `pipeline.index.point_id(chunk_id)`.
2. Depois de validar o estado inicial, remover explicitamente apenas `decision_revision` do payload desse ponto da fixture Qdrant, com confirmação síncrona. Ler novamente e afirmar ausência do campo, mesmo ID e mesma identidade de dono/versão/chunk/chave. Esta passa a ser a precondição deliberada de projeção divergente; não alterar Postgres, produto ou decisão histórica e não usar mock.
3. Executar a primeira reconciliação já existente e manter `state == complete`. Comparar metadados reparados com os valores autoritativos guardados, conferir identidade completa e ID inicial. As verificações atuais de revisão positiva, evento e tamanho do hash podem permanecer, mas não substituem essas igualdades.
4. Preservar a segunda reconciliação e contagem `before == after == 1`. Exigir também ponto com mesmo ID, mesma identidade e mesmos metadados de decisão/entrada: contar um ponto sozinho não prova preservação do ID nem convergência do payload. Não exigir igualdade de generation/job/ack timestamps ou ausência de chamadas de embedding, pois reparo pode renová-los sem mudar identidade ou decisão.
5. Preservar remoção explícita do ponto no final; verificar ausência antes do reparo, exigir o terceiro retorno `complete` e recuperar o ponto pelo ID original. Conferir contagem 1 e identidade/metadados restaurados. Assim o mesmo caso cobre payload divergente, reparo repetido e ponto ausente sem duplicação ou troca de IDs.

Trocar somente a linha 130 por uma asserção de presença faria as duas primeiras reconciliações operarem sobre projeção já correta. O arranjo de divergência explícita preserva a intenção original e evita reduzir C13 a uma prova de sucesso sem defeito a reparar. Outros casos C13 (ack ausente, fencing, indisponibilidade) permanecem intactos; esta proposta não afirma cobrir todos eles.

## Status e limitações

- Diagnóstico estático e proposta: concluídos por leitura, sem atribuir Passou ao comportamento executável.
- C13 / ING-REP-001: **Falhou** na evidência preexistente; nova execução: **Não executado**, conforme escopo. A proposta não apaga a falha nem encerra EVAL-INT-001.
- Produto, testes e casos aprovados: nenhuma alteração; proposta depende de registro do gate de alteração pelo responsável, citando a delegação quando aplicável, e de revisão por outro provedor. Este relatório do executor OpenAI não é revisão independente.
- Pytest, serviços, chamadas pagas e RAGAS: **Não executado**. Crédito OpenRouter não é dependência desta análise offline; eventual avaliação/prova integrada segue planejamento separado. Não há alegação de suíte atual verde, diff RAGAS, aceite G4 ou conclusão da T-017.
- Validador obrigatório de retomada: **Passou**, executado com `uv run validar-governanca` nesta sessão; não é teste C13. Sem commit.

## Identificação dos fontes lidos

Hashes SHA-256 para identificar a leitura no checkout compartilhado, sem alegar snapshot completo da aplicação ou prova integrada:

- `packages/ingestion/tests/test_ressalvas_reconciliacao.py`: `58805f6b8f3b395d6e5936e49203c8645a422114490fb19a1abdca1eb9361582`
- `packages/ingestion/src/training_ingestion/protocol.py`: `25b30203eaf4b85f6abb4bff358376db45fbddf4b9fd2208dda86691a7808f2a`
- `packages/ingestion/src/training_ingestion/indexing.py`: `d5ef08f7b42fefdc60ce1c70cc7ad972a7fbf7cf1a83e465f92f708521c35b27`
- `packages/ingestion/src/training_ingestion/reconciliation.py`: `d1f5f627fc6b106a9a75f1dcd02d85e1f627f8e0d24c5bd9ae76db16b0399dbe`
- `packages/lineage/src/training_lineage/repository.py`: `e2ec8d2e9c488001d5aa741ae214f4049ecc23de4088a1a65d14fba60579e9c5`
