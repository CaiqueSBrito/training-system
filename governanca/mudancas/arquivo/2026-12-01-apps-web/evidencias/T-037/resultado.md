# Resultado da T-037

Status: Passou.

- AUT-CSR-002: GET autenticado, mesma origem, no-store em sucesso/erro, HMAC estável, recuperação para logout e troca de senha, duas abas, 401 sem sessão válida, POST recusado. AUT-CSR-001 preservado; token de outra sessão continua 403; compatibilidade com tokens anteriores ao upgrade comprovada.
- T-029 nits O1/O2: pico de acumulação de 20 MiB abaixo de 1,6 corpo no caso novo, sem bytes(buffer); import privado removido; root_path coberto; UUID malformado com mesmo 404; 503 tipado no OpenAPI; nome não ASCII cru recusado com 400.
- T-029 A1: três envios adicionais do dono com corpo lento recebem 429 sem leitura e outro dono envia normalmente; prazo total dá 408 sem pedido, conteúdo ou job, libera dono/vaga e permite upload subsequente. Caso cobre configuração padrão/arquivo/ambiente e alias API_ prioritário; 408 no OpenAPI.
- Prova final: uv run pytest apps/api -q, 208 passed; segredos API_ATTEMPT_KEY_SECRET e API_CSRF_SECRET efêmeros. Única execução após a ampliação msg_332c3d57fa94, sem repetição para obter sucesso; primeira execução (203 passed) preservada em pytest-inicial.txt.
- Hashes: Passou, 17 arquivos Python preexistentes, incluindo todos os hashes congelados nas tarefas; snapshot.json também confere ao fim da prova.
- Governança: Passou em validador.txt; nenhum frontmatter editado pelo worker.

Configurar API_CSRF_SECRET aleatório independente no backend antes de iniciar o app; regenerar tipos da web a partir do OpenAPI (CsrfResponse adicionado a GET /auth/csrf e login; UploadError para 408/503). DOCUMENTS_BODY_TIMEOUT_SECONDS tem padrão 60; API_DOCUMENTS_BODY_TIMEOUT_SECONDS também é aceito e prioritário.

Não executado: revisão independente Anthropic e revisão seguranca-llm, a cargo do coordenador; não houve helpers nem revisão própria tratada como independente. Não executado: nova prova HTTP em socket; o escopo solicitado foi a suíte apps/api, com HTTP ASGI real e Postgres descartável real. O limite de corpos em andamento é por dono/processo, não distribuído entre réplicas; os limites persistidos continuam transacionais no Postgres.

O worker não executou commit/push/deploy, não adicionou dependências nem alterou apps/web ou casos congelados. Houve commits concorrentes do coordenador durante a prova inicial, incluindo a linha API_CSRF_SECRET adicionada pelo worker em .env.example; o snapshot final registra os arquivos exercitados e não atribui esses commits ao worker.
