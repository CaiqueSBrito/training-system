# Resultado T-037 R2

Status: Passou.

- N1: testes novos de desconexão ASGI após corpo parcial e cancelamento da tarefa verificam liberação de dono/vaga global, ausência de pedido/conteúdo/job e sucesso do envio seguinte. O finally existente já atendia; nenhuma alteração de produto nesse caminho.
- N2: parâmetro de documento publica string com format: uuid no OpenAPI, preservando o mesmo 404 para UUID malformado/inexistente/outro dono.
- N3/N4: README e .env.example documentam API_CSRF_SECRET, GET /auth/csrf e API_DOCUMENTS_BODY_TIMEOUT_SECONDS como nome canônico. DOCUMENTS_BODY_TIMEOUT_SECONDS permanece alias legado compatível, com prioridade da forma API_. README também corrige a orientação antiga de permitir cookie inseguro e de usar SHA-256 nas chaves de tentativas (atualmente HMAC).
- Segurança: API_CSRF_SECRET exige >=32 bytes UTF-8 e valor diferente de API_ATTEMPT_KEY_SECRET; HMAC usa b"csrf-v1:" antes do bearer de sessão. As comparações de CSRF continuam constantes sobre digests. Tokens sem domínio já emitidos continuam aceitos pelo digest gravado da própria sessão; teste novo comprova recuperação do novo token e validade simultânea do anterior.
- Casos congelados: Passou com uma exceção explicitamente autorizada. Mensagem Orca msg_afd4698c86d3 autorizou somente duas expectativas do test_api_csrf_recuperacao.py (rótulo e exemplos de segredos >=32 bytes); diff e hashes antigo/novo em alteracao-caso-r2.txt. Os demais 19 arquivos preexistentes permanecem intactos; casos-intactos-r2.txt inclui hashes de todos os 20 arquivos e dos casos aprovados nas tarefas. Nenhum frontmatter foi editado pelo worker; cabe ao coordenador atualizar o hash aprovado dessa exceção.
- Prova única: uv run pytest apps/api -q, 219 passed, segredos independentes e efêmeros no ambiente, valores não registrados; saída integral em pytest-r2.txt.
- Validador: Passou, saída em validador-r2.txt.

A contagem de 408 na cota de envios foi retirada desta rodada pela mensagem Orca msg_afd4698c86d3, com risco residual aceito pelo coordenador: múltiplas contas ainda podem ocupar as vagas globais por até o prazo, sem consumir cota por janela ao expirar. Não foi criada migração nem tabela/evento de timeout; os limites de um corpo por dono/processo e o prazo total permanecem. Não se atribui uma decisão específica desse risco ao humano.

Não executado: nova revisão independente Anthropic/seguranca-llm e nova prova HTTP em socket; o escopo de prova foi pytest com HTTP ASGI e Postgres descartável reais. Sem dependência nova, commit, push ou deploy pelo worker. Nenhuma alteração em apps/web.

Snapshot dos arquivos da API, casos, README e .env.example idêntico ao início da prova (snapshot-r2.json).
