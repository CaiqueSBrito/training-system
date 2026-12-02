Revisor: security-reviewer (seguranca-llm), somente leitura, T-028 R5.

# Revisão de segurança — T-028 R5

## Veredito: **Falhou**

N2 permanece contornável por divergência na interpretação de nomes de partes. N3 retorna sem solicitar retentativa quando o fencing recusa a gravação. Os limites continuam impondo orçamento ao filho, mas não garantem isolamento de memória do host. Não identifiquei laço ilimitado introduzido pela classificação transitória.

Revisão estática, somente leitura. Não executei testes, payloads ou chamadas de rede; não li `.env` nem alterei arquivos. Os resultados descritos pelo autor não foram reproduzidos nesta revisão.

## Achados

### N2-R5 — Baixo: nome percent-encoded ainda permite excluir XML do orçamento

**Status: Falhou.**

**Local principal:** `packages/contracts/src/training_contracts/documentos.py:280-282`.  
**Controle afetado:** `documentos.py:337-344`.

O validador aplica `unquote()` ao `Override.PartName`, mas compara o resultado com os nomes literais do ZIP. O consumidor python-docx preserva os caracteres percent-encoded nesses nomes. Isso permite que os dois leitores classifiquem a mesma parte de maneira diferente.

**Caminho estático verificável:**

1. O atacante fornece um DOCX contendo o membro literal `word/media/%61.png`.
2. O manifesto declara um `Override` com `PartName="/word/media/%61.png"` e content type `application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml`.
3. Uma relação `officeDocument` aponta para esse membro literal. O pacote conserva o `word/document.xml` exigido pelo validador.
4. `_candidata_midia()` aceita o nome como candidato à exceção de mídia.
5. Em `:280`, o validador transforma o nome declarado em `word/media/a.png`. Como esse nome não corresponde à candidata literal, não a inclui em `xml_midia`.
6. O python-docx procura o Override e o membro usando o nome literal `%61.png`, seleciona `DocumentPart` e interpreta o conteúdo como XML.

**Confirmação no consumidor instalado:**

- `docx/opc/pkgreader.py`: `_ContentTypeMap` guarda o nome do Override sem percent-decoding.
- `docx/opc/packuri.py`: `from_rel_ref()` preserva percent-encoding; `membername` apenas remove a barra inicial.
- `docx/opc/phys_pkg.py`: `_ZipPkgReader.blob_for()` lê esse nome literal.
- `docx/opc/part.py:182-195,231-233`: seleção por content type e interpretação de `XmlPart`.
- `docling/backend/msword_backend.py:1110-1133`: entrega o pacote ao python-docx.

**Impacto:** XML pode escapar dos tetos de **32 MiB por parte e 48 MiB acumulados**, continuando sujeito aos limites gerais do pacote, de compressão e do filho. O limite downstream padrão da Docling é de 128 MiB por membro, portanto não recompõe o teto perdido de 32 MiB.

[INFERENCE] Um XML acima de 32 MiB, mantendo o pacote abaixo dos demais limites, alcança o parser sem essa recusa antecipada. Não executei essa construção. O impacto demonstrado pelo código é quebra do orçamento específico de XML, não execução de código nem escape dos RLIMITs.

**Correção recomendada:** comparar também o nome literal utilizado pelo consumidor, conservadoramente incluindo todas as correspondências. Alternativamente, retirar a exceção de mídia quando houver ambiguidade de nomes. Acrescentar regressão com percent-encoding literal, nos dois modos de validação.

## Conferência de N3

**Status: Passou para o comportamento solicitado.**

Em `apps/worker/src/training_worker/jobs.py`:

- `:168-170`: `touch(False)` retorna antes de levantar `IngestaoTransitoria`.
- `:174-176`: `finish(False)` retorna.
- `:128-133`: execução esgotada também retorna quando cercada.

O pedido da execução nova fica protegido pelo filtro de `job_id` e `attempt`. O conteúdo só é apagado após um `finish` efetivo.

**Ressalva residual:** retornar normalmente não cerca o acknowledgment da própria fila. A Procrastinate chama `finish_job` após o retorno normal (`procrastinate/worker.py:173-191`), e o SQL filtra por id/status, não por tentativa (`procrastinate/sql/schema.sql:290-317`). Assim, numa recuperação de worker zumbi, a execução antiga ainda pode marcar o mesmo job como concluído enquanto a nova trabalha; a reconciliação pode reenfileirar o pedido.

Isso não desfaz a correção do **retry explícito** nem permite publicação dupla pelo caminho revisado. Não estabeleci um caminho pelo qual somente o documento provoque o heartbeat vencido; portanto, não classifico essa ressalva como novo achado explorável.

## Contenção pelos novos limites

**Status: Passou quanto à presença dos limites por processo. Não constitui garantia de contenção do host.**

- `config.py:20-26`: DATA de 4 GiB, AS de 16 GiB, CPU de 300 s e prazo de 600 s.
- `isolation.py:58-64`: limites hard/soft aplicados antes da execução do alvo.
- `isolation.py:116-125`: prazo excedido, morte anormal, ausência de resposta e indicação de recurso geram `ResourceRejected`.
- `jobs.py:77-78`: recusa definitiva, sem retry.

Os 16 GiB são teto de espaço **virtual**, não reserva de RAM. `RLIMIT_DATA` limita o segmento de dados e alocações abrangidas pelo kernel, mas não equivale a teto total de RSS. O processo pai também permanece fora desses limites.

Portanto, o aumento não remove a contenção finita do filho, mas permite consumo significativo antes da recusa. Não há base nesta revisão para afirmar que um host com memória insuficiente ficará protegido contra pressão/OOM. Cgroup/container com orçamento agregado continua necessário para essa garantia; a calibração com documentos legítimos não a substitui.

## Classificação transitória e retentativas

**Status: Passou — nenhum laço ilimitado identificado.**

- `isolation.py:70-87`: recursos e falhas de parse têm precedência sobre a classificação genérica.
- Exceções da conversão são encapsuladas como `IngestionError("falha_no_parse")` em `core.py:98-111`, levando à recusa definitiva.
- `protocol.py:480-503`: tabela explícita para erros transitórios conhecidos.
- `jobs.py:37-41,166-172`: máximo de oito tentativas por job; esgotamento encerra o pedido.
- `touch(False)` impede o retry da execução já cercada.

Falhas transitórias reais ainda multiplicam trabalho, mas de forma limitada. A reconciliação permite até três reenfileiramentos de pedidos sem job ativo; não reinicia automaticamente um pedido já terminal. O risco anterior de ocupação da capacidade/equidade entre donos continua residual, sem evidência de novo ciclo infinito.

## Cobertura e limitações

**Arquivos principais revisados:** `isolation.py`, `jobs.py`, `config.py` e `training_contracts/documentos.py`.

**Apoio ao rastreamento:** reconciliação, repositório de pedidos, parser/protocolo de ingestão, testes R5 e de limites R4, implementação instalada de python-docx/Docling e finalização SQL da Procrastinate. Também foram lidos a revisão R4 e o relatório R5 do autor.

**Execução de testes:** Não executado, conforme atribuição.

**Conclusão:** corrigir a correspondência de nomes em N2 antes de considerá-lo encerrado. N3 e os tetos de retentativas estão presentes, com as ressalvas de fila e contenção do host descritas acima.