# T-028 — transporte Qdrant/httpx, R6

**Passou**: focal única com 117 testes, exit 0, 0,24 s de pytest. Comando/saída
preservados em `pytest-transporte-r6.txt`. Nenhuma chamada de rede/API, banco ou
Qdrant foi necessária: exceções reais dos SDKs foram construídas em memória.
Não houve build, lint, formatter ou teste intermediário, nem commit.

## Correção

`DurableIngestionProtocol._failure_category` agora examina a cadeia somente quando
a raiz é `ResponseHandlingException` do Qdrant ou exceção de transporte/status do
httpx. O SDK usa o mesmo wrapper tanto em `send_inner` (transporte) quanto na
validação de resposta 200; portanto o wrapper sozinho não comprova rede.

| Evidência na cadeia do wrapper | Categoria/flag |
| --- | --- |
| httpx NetworkError, TimeoutException ou RemoteProtocolError | storage / True |
| ConnectionError ou TimeoutError do Python | storage / True |
| OSError com errno inequívoco de conexão/rede (ECONNREFUSED, ECONNRESET, ECONNABORTED, ENETDOWN, ENETUNREACH, EHOSTUNREACH, ETIMEDOUT, EPIPE, ENOTCONN) | storage / True |
| TypeError, ValueError/validação, LookupError, AttributeError, AssertionError, URL/protocolo local inválido, decodificação ou redirects excessivos | internal / False |
| HTTPStatusError ou UnexpectedResponse, mesmo com causa de rede antiga | internal / False (política HTTP preservada) |
| Wrapper sem causa reconhecida, malformado, cíclico sem evidência ou cadeia além de 64 exceções | internal / False |

Causa explícita tem precedência sobre contexto; contexto suprimido não é usado.
O `source` próprio do Qdrant é considerado. Erro de programação ou resposta HTTP
em qualquer ramo prevalece sobre evidência de rede antiga. Isso evita repetir
HTTP 4xx (incluindo 408/429), erros de validação e bugs envolvidos pelo SDK.
HTTP 5xx também não ganhou política de retry nesta mudança: resposta de servidor
não é evidência de falha de transporte. Não há inferência a partir de mensagens.

Exceções tipadas do protocolo/modelo e a tabela anterior de TimeoutError,
PermissionError, OperationalError e errnos de recurso continuam com seu tratamento
original fora dos wrappers de transporte. RuntimeError genérico fora dessa
família não passa a ser transitório por ter uma causa arbitrária.

## Testes e sigilo

Arquivo novo, escrito antes do código:
`packages/ingestion/tests/test_classificacao_transporte_r6.py`.

Casos: Qdrant com conexões/timeouts/httpx e errnos de rede; httpx direto;
programação/validação sem rede; HTTP 4xx e 5xx com causa antiga de rede;
source/cause/context; contexto suprimido; veto por programação; ciclos;
fontes malformadas; cadeia longa; classe de erro cujo __str__ lança exceção.
Nenhuma mensagem, URL, corpo ou header é lido para classificar; nenhum log é
emitido. O teste confirma que mensagens privadas não entram no retorno/log.

A focal também cobre a tabela antiga da ingestão, errnos de recurso e
classificação do worker. Sem alteração de contracts, Dockerfiles, casos congelados,
frontmatter ou dependências. Os quatro hashes G3 foram conferidos por leitura:

- `apps/worker/tests/conftest.py`: `76e95dfe5997e8a803ac264ef25e47b787a3c3f9b22f3a9c7d86c3b3abd9b5f0`
- `apps/worker/tests/test_worker_config.py`: `7893e1ed6c40c51076f5dc5eb8886ae1070c070b37ea1ee8f05ff29619c9d91f`
- `apps/worker/tests/test_worker_documentos.py`: `8d1a1f0c79c15c922488e2d8334179bf645a8ae9c7d62ad95e1f7b9e403d5fb4`
- `packages/lineage/tests/test_worker_migrations_t028.py`: `ed2019c26bb3feead76d49d243f88e98ca778eab67b0fe51aae609eb2f440345`

Governança final: **Passou**, exit 0.
`governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva`

A prova é focal e isolada: não é nova suíte integral, prova de disponibilidade do
Qdrant, execução de modelo ou substituição de evidências anteriores. Cabe ao
coordenador obter a reavaliação e registrar os gates necessários.
