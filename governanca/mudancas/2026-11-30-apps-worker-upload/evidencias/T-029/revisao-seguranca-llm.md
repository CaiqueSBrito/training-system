Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit d843ab8, 2026-12-02.

# Revisão de segurança da T-029 (commit d843ab8): API de documentos

**Veredito: Falhou.** Há um achado de severidade média: um único usuário autenticado consegue manter o envio de documentos indisponível para todos. Os outros itens pedidos passaram, com quatro observações que não bloqueiam. Não editei nada, não rodei testes e não abri o `.env`.

## Achado A1 (Médio, disponibilidade): um usuário ocupa todas as vagas de envio com corpo lento

**Onde:**
- `apps/api/src/training_api/app.py:82`: o orçamento de envios é um só para o processo inteiro (`BoundedSemaphore(4)`), sem limite por dono.
- `apps/api/src/training_api/document_routes.py:95-97`: a vaga é ocupada antes de ler o corpo.
- `document_routes.py:99`: a pré-checagem só conta pedidos já gravados.
- `document_routes.py:101-105`: o laço que lê `request.stream()` não tem prazo nem taxa mínima.
- `.venv/.../uvicorn/protocols/http/httptools_impl.py:78-79,139-141,345-346`: o uvicorn 0.54 só tem o timeout de keep-alive, que é cancelado enquanto a requisição está ativa. Não há prazo para receber o corpo.

**Caminho do ataque:**
1. O atacante cria uma conta. O cadastro é aberto, só com limite de tentativas.
2. Abre 4 conexões `POST /documents` com sessão, token CSRF válido, `X-File-Name: a.md` e `Content-Length: 1000` (não chega a dar 413).
3. Manda o corpo um byte por vez, devagar.
4. Enquanto isso, todo envio de qualquer outro usuário recebe 503 em `:96-97`. Esses envios nunca terminam, então nada é gravado e os limites de 10 por hora e 2 ativas nunca disparam.

Em desenvolvimento a vaga fica presa sem prazo. Em produção, o Caddy planejado (`governanca/mudancas/2026-12-01-deploy-producao/design.md`, §6, `read_body 60s`) só derruba a conexão depois de 60 s, e o atacante reabre logo em seguida. O bloqueio continua sem interrupção com 4 conexões.

**Correção:**
- (a) Limitar envios em andamento por dono a 1. Por exemplo, um `set` de donos em `app.state` protegido por `Lock`, com 429 `ingestoes_simultaneas` antes de ocupar a vaga global e liberação no `finally`.
- (b) Pôr um prazo total para receber o corpo: `with anyio.fail_after(settings.documents_body_timeout_seconds)` em volta do laço de `:101-105`, respondendo 408 ou 413 sem gravar nada. A configuração é nova, mas não é dependência nova.
- (c) Caso de teste: 4 envios lentos do mesmo dono não podem bloquear o envio de outro dono.

## O que passou

| Item | Status | Evidência |
| --- | --- | --- |
| Autorização por dono e IDOR | Passou | Todas as rotas dependem de `current_owner_id` (`document_routes.py:77,129,134`), que vem só da sessão (`auth.py`, `current_user`/`current_owner_id`). `get` filtra por dono e id juntos (`packages/lineage/src/training_lineage/documentos.py:82-85`) e `list` filtra por dono (`:87-92`). `pedido_id` é tipado como UUID (`:134`). A resposta (`_public`, `:49-53`) não expõe dono, sha256, job nem bytes. |
| DELETE por id | Não se aplica | Não existe rota de exclusão. O design §2 diz "sem exclusão nesta mudança", e o gatilho do banco recusa `DELETE`/`TRUNCATE` de `document_request`. |
| CSRF | Passou | `POST /documents` tem `Depends(require_csrf)` (`:75`). `csrf.py` compara em tempo constante o digest do `X-CSRF-Token` com o token da sessão. A rota não declara corpo, então sessão e CSRF rodam antes de ler qualquer byte. O cookie é `__Host-`, Secure, HttpOnly e `SameSite=lax` (`auth.py:166-171`). Não há `CORSMiddleware`, e os cabeçalhos próprios (`X-File-Name`, `X-CSRF-Token`) forçam preflight entre origens. |
| Limite de 20 MiB e Content-Length mentiroso | Passou | `Content-Length` acima do teto dá 413 antes de ler (`:81-87`; padrão em `config.py:44`). A leitura em streaming guarda no máximo teto + 1 bytes e devolve 413 sem ler o resto (`:101-106`). Com Content-Length menor que o real, o servidor corta no tamanho declarado; com Content-Length maior, a desconexão vira 503 genérico; com `Transfer-Encoding: chunked`, a contagem do stream vale. Um Content-Length malformado cai no `except ValueError` e a contagem continua. O `ChatBodyLimit` só age em `POST /chat` (`chat_body.py:13`), então não acumula o corpo do documento. |
| Formato pela assinatura | Passou | `detectar_formato` (`packages/contracts/src/training_contracts/documentos.py:316-340`) decide pelo conteúdo: `%PDF-` mais `%%EOF` no fim; `PK\x03\x04` mais checagem do fim do arquivo zip e das partes obrigatórias do DOCX; senão Markdown em UTF-8 estrito sem caracteres de controle (`:307-313`). A extensão tem de concordar com o formato detectado (`:331`), e o `Content-Type` é ignorado. Todos os offsets de `struct` estão protegidos. Qualquer outra exceção vira 503 sem detalhe. |
| Nomes de arquivo | Passou | `normalizar_nome_arquivo` (`contracts/.../documentos.py:107-131`) fica só com o último componente depois de `/` ou `\`, aplica NFC, remove as categorias Unicode `Cc/Cf/Cs/Co/Zl/Zp` (inclui controles bidi e de largura zero), tira pontos e espaços do começo e corta em 255 caracteres. Por isso `..` vira vazio e dá 400. O banco reforça com o CHECK `document_request_filename` (`tables.py:336`). O nome nunca vira caminho: o worker grava `'documento' + extensão` com `O_EXCL\|O_NOFOLLOW` (`apps/worker/.../jobs.py:145-146`). Na tela, React renderiza como texto (`apps/web/src/components/documents/DocumentsPanel.tsx:266`), e o lint proíbe `innerHTML`. |
| Limites por usuário sem condição de corrida | Passou | A transação toma `pg_advisory_xact_lock(28001, hashtext(owner))` (`lineage/documentos.py:60-61`) e só depois conta os envios na janela e os pedidos ativos (`:63-72`). Em READ COMMITTED, cada comando dessa contagem vê tudo que o dono anterior da trava já gravou. A inserção acontece na mesma transação (`document_routes.py:64-71`). Uma colisão de `hashtext` entre donos só serializa mais, não deixa passar. A pré-checagem sem trava (`:54-56`) só economiza leitura de corpo; a checagem que vale é a que roda sob a trava. |
| Enumeração por códigos de erro | Passou | Pedido de outro dono e pedido inexistente recebem o mesmo `404 'Not Found'` (`:136-137`). Um id que não é UUID recebe 422, o que não revela nada. Os 429 só falam dos números do próprio usuário. |
| Vazamento de detalhes internos | Passou | As recusas só trazem um motivo do enum (`:44-46`). O `except Exception` (`:112-115`) responde 503 com mensagem fixa e registra no log apenas o nome do tipo da exceção. `DocumentsNoStore` força `no-store` em todas as respostas de `/documents*`. Nas rotas GET, um erro de banco cai no 500 genérico do Starlette, sem detalhe. |
| Exclusão apaga bytes e índices | Não se aplica | Não há rota de exclusão. Os bytes são apagados quando a ingestão termina, no `finish` (`lineage/documentos.py`, `DELETE` do conteúdo na mesma transação), mas isso é do DOC-ARM-001 da T-028, não da T-029. |
| Pedido e job na mesma transação | Passou | `enqueue_ingestion` exige transação aberta e usa a conexão psycopg dela (`fila.py:32-40`). Conferi na Procrastinate instalada: o `_get_cursor` usa `nullcontext(connection)` e não faz commit (`.venv/.../procrastinate/sync_psycopg_connector.py:147-160,211-217`). Uma falha em qualquer passo desfaz pedido, bytes e job juntos, e o aviso ao worker só sai no commit. |

## Observações que não bloqueiam

- **O1 (memória, `document_routes.py:107`):** `bytes(buffer)` copia o corpo e dobra o pico para cerca de 40 MiB por envio, ou uns 160 MiB com 4 envios. O `bytearray` serve direto para `detectar_formato`, `sha256` e psycopg.
- **O2 (`document_routes.py:88-92`):** um `X-File-Name` com bytes não ASCII crus é aceito com caracteres trocados, porque o texto chega em latin-1 e é recodificado em UTF-8. Recomendo recusar com 400 quando `not encoded.isascii()`.
- **O3 (`contracts/.../documentos.py:28`):** marcas combinantes (categoria `Mn`) não são limitadas, então um nome pode ficar visualmente poluído dentro dos 255 caracteres. Só o próprio dono vê, renderizado como texto. Risco baixo.
- **O4 (retenção):** o usuário não tem como apagar um documento já `pronto`, com seus trechos, vetores e o registro do pedido. Isso vem do escopo do G1, não da T-029. Vale registrar como retenção residual, junto com as tuplas mortas, o WAL e os backups já apontados na revisão da T-028.

## O que foi revisado

- **Código:** `document_routes.py`, `lineage/documentos.py`, `lineage/fila.py`, `contracts/documentos.py` (inteiro), `csrf.py`, `auth.py` (`current_user`, cookie, estratégia), `app.py` (montagem), `chat_body.py`, `browser.py`, as colunas e CHECKs de `tables.py`, o uso do nome em `apps/worker` e `packages/ingestion`, e a exibição do nome em `apps/web`.
- **Requisitos:** `delta.md` e `design.md` §§3, 4, 10 e 11 da mudança, e §6 do design do deploy em produção (borda do Caddy).
- **Bibliotecas instaladas:** a Procrastinate (conexão e commit) e o timeout do uvicorn.

A T-029 volta a passar quando o A1 for corrigido (limite de envios em andamento por dono e prazo para receber o corpo) e tiver um caso de teste cobrindo.