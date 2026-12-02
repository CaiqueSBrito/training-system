# T-028 — correção de contratos R6 (N2-R5)

Executor: openai, papel arquiteto, fallback anthropic informado pela coordenação; dispatch `ctx_5a9ac3900caa`.
Fonte: `revisao-seguranca-llm-r5.md`, achado N2-R5. Revisões google e seguranca-llm pendentes, a solicitar pelo coordenador; nenhum gate concedido, sem commit.

## Alteração

Em `packages/contracts/src/training_contracts/documentos.py`, `_xml_em_midia` considera tanto o `Override.PartName` literal usado pelo python-docx quanto a forma decodificada por `unquote`, conservando a normalização de caminho existente. Quando o content type é XML, todas as correspondências entram no orçamento XML.

Se as duas formas correspondem a membros distintos, a ambiguidade fecha a exceção para todas as candidatas a mídia, inclusive quando o Override declara imagem. Colisões de nomes ao ignorar caixa também fecham a exceção, evitando sobrescrita de nomes no índice. O fechamento faz os membros contarem nos limites existentes; não altera os tetos de 32 MiB por parte e 48 MiB acumulados, nem os demais limites do pacote ou a verificação de descompressão.

Nenhuma nova dependência, contrato público ou alteração em worker/ingestion/tarefa. Casos preexistentes e congelados não foram editados. As alterações documentais da T-037 pertencem ao despacho anterior e não fazem parte desta correção.

## Casos novos

`packages/contracts/tests/test_documentos_xml_r6.py`: 18 casos parametrizados, escritos antes da alteração do produto, sem execução intermediária:

- Override XML percent-encoded com membro literal `word/media/%61.png` e com membro decodificado `word/media/a.png`, conferindo separadamente os tetos por parte e acumulado.
- Colisão entre os dois membros, com Override XML ou imagem, fechando a exceção de mídia.
- Colisão por caixa entre membros, fechando a exceção de mídia.
- Controles de imagem PNG legítima (assinatura, IHDR, IDAT comprimido e CRCs reais), com nome comum e com percent-encoding literal sem colisão, preservando a exceção.

Todos os cenários abrangem `verificar_descompressao=False` e `True`. Os pacotes têm manifesto e relação officeDocument; o ataque literal aponta a relação para o nome percent-encoded. Tetos focais menores exercitam o orçamento com arquivos pequenos, sem alocações de dezenas de MiB e sem mudar os padrões do produto. A prova cobre a classificação de contratos; não executa Docling/python-docx nem comprova ingestão completa.

SHA-256 do arquivo novo: `bd80a0be73d6cfdb11c8fa64942f00cf0fa177cb9c17b04e7ef4c6e9964a950d`. Este hash identifica a entrega e não registra aprovação de casos.

## Evidência

| Verificação | Status | Evidência / limite |
| --- | --- | --- |
| Focal de contratos, única execução final: `uv run --no-sync pytest packages/contracts/tests -q` | Passou | `pytest-contratos-r6.txt`: 424 passed in 1.71s; exit 0, incluindo os 18 casos R6 |
| Testes intermediários, lint, build e formatters | Não executado | Conforme instrução do despacho |
| Validador de governança neste despacho | Não executado | Despacho restrito à focal final de contratos; sem commit; o coordenador mantém a validação de integração |
| Revisão independente google | Não executado | Solicitar pelo coordenador |
| Reavaliação seguranca-llm | Não executado | Solicitar pelo coordenador; o autor não concede encerramento do achado |

As ressalvas sobre fila e contenção do host da revisão R5 permanecem fora do escopo. Não há alegação de aprovação integral da T-028.
