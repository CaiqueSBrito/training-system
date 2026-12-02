# Revisão de contratos `google` — T-028 R6 (N2-R5)

Revisor: `google` (worker Orca `task_cef4ca25ceac`, dispatch `ctx_3949688856d0`) | Data: 2026-12-02  
Commit revisado: `a8af2a6cb4` (`packages/contracts/src/training_contracts/documentos.py`, `packages/contracts/tests/test_documentos_xml_r6.py`)  
Referências lidas: `governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/revisao-seguranca-llm-r5.md`, `relatorio-contratos-r6.md`, `pytest-contratos-r6.txt`.  
Escopo: revisão estática somente leitura (sem repetir suíte, sem testes/payloads, sem gates e sem commit).

## Veredito

**Aprovado.** A correção em `_xml_em_midia` fecha o achado N2-R5 de forma conservadora, trata ambiguidades de alias percent-encoded e colisão de caixa sem recusar mídia legítima, preserva todos os limites e a assinatura pública de `training_contracts.documentos` e traz 18 casos de regressão coerentes.

## Conferência ponto a ponto

| Critério | Análise (`arquivo:linha`) | Status |
| --- | --- | --- |
| **Correspondência literal e decodificada (N2-R5)** | `packages/contracts/src/training_contracts/documentos.py:282-293`: para cada `Override`, calcula tanto `literal = posixpath.normpath(parte).lstrip('/').lower()` (caminho usado pelo `python-docx`) quanto `decodificado = posixpath.normpath(unquote(parte)).lstrip('/').lower()` (leitores que decodificam URI). Quando `eh_xml` é verdadeiro (`+xml`, `application/xml` ou `text/xml`), inclui `literais \| decodificados` em `xml_nomes`, fechando o contorno do membro literal `word/media/%61.png` nos tetos por parte e acumulado (`documentos.py:352-356`). | Conforme |
| **Ambiguidade de alias sem recusa indevida de mídia legítima** | `documentos.py:288-291`: se `literais` e `decodificados` existem ambos e apontam para conjuntos distintos (`literais != decodificados`), levanta `ValueError('Nome de parte ambíguo')` antes mesmo de filtrar por `eh_xml`, capturado em `:308-309` para retornar `set(candidatas)` (fecha a exceção de mídia). Para mídia legítima sem colisão (nome comum `word/media/foto.png`, nome percent-encoded literal sem par decodificado `word/media/%61.png`, ou nome com espaço decodificado sem par literal), não há ambiguidade e, sendo `eh_xml` falso, a exceção de mídia é preservada. | Conforme |
| **Colisão de caixa** | `documentos.py:269-273`: substitui o dicionário 1:1 anterior (que sobrescrevia colisões silenciosamente) por agrupamento `nomes.setdefault(nome.lower(), set()).add(nome)`. Havendo qualquer grupo com mais de 1 nome distinto (`len(grupo) > 1`), retorna `set(candidatas)`, impedindo dissimulação por diferença de caixa sem afetar pacotes legítimos. | Conforme |
| **Preservação de limites e assinatura pública** | `LimitesDocx` (`documentos.py:187-197`: `1000`, `128 MiB`, razão `100`, `32 MiB` por parte XML, `48 MiB` total XML), `detectar_formato` (`documentos.py:387-388`), enums, modelos e exceções permanecem inalterados. | Conforme |
| **Cobertura dos casos novos (R6)** | `packages/contracts/tests/test_documentos_xml_r6.py:69-112`: 18 casos parametrizados (`verificar_descompressao` `False` e `True`) cobrindo `Override` XML literal e decodificado nos tetos `parte` e `total` (8), alias ambíguo com `image/png` e XML (4), controles positivos de PNG real com nome comum e percent-encoded sem colisão (4) e colisão de caixa (2). Prova do autor em `pytest-contratos-r6.txt`: `424 passed in 1.71s` (exit 0). | Conforme |

## Achados

Nenhum achado.
