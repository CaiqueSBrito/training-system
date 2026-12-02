# Delta — implementação runtime do chat

Os requisitos da spec viva de chat são implementados sem alteração semântica nesta mudança. Exceção: RAG-REC-005, acrescentado em 2026-12-02 por delegação do humano depois que a comparação RAGAS da T-036 mostrou perda de recall pelo corte do reranker. Decisões técnicas e defaults operacionais no design e proposta, com limites e calibração explícitos.

## ADICIONA

### RAG-REC-005 — Vizinhos da mesma subseção
QUANDO o modo for `consulta` e um chunk passar o corte do reranker, o sistema DEVE acrescentar ao contexto os chunks imediatamente vizinhos, em ordem de leitura, da mesma versão e da mesma seção canônica (caminho de seção igual, ou um prefixo do outro), já autorizados, até o orçamento de tokens do contexto, sem ultrapassar o limite de itens nem incluir chunk de outra subseção. (Achado da T-036; padrão de expansão por vizinhança)

- Cenário: Dado um chunk selecionado seguido de um bloco curto da mesma subseção que ficou abaixo do corte, Quando o contexto é montado, Então o bloco curto entra no contexto e a citação continua exata.
- Cenário: Dado um vizinho de seção irmã ou não relacionada, ou não autorizado, Quando o contexto é montado, Então ele não entra.
- Cenário: Dado o orçamento de tokens esgotado, Quando há vizinhos restantes, Então eles ficam de fora sem quebrar o contexto.

## MODIFICA

## REMOVE
