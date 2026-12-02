Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit 1ddf10d, 2026-12-02.

# Revisão de segurança T-037 (apps/api, commit 1ddf10d): **Passou**

Não encontrei nenhum achado bloqueante. Ficam três observações não bloqueantes, listadas no fim. A revisão foi feita só lendo o código: não rodei testes nem payloads e não li `.env`.

## Recuperação do CSRF (GET /auth/csrf)

**Outra origem não consegue obter o token.**
- **CORS:** a API não tem CORS. A busca por `CORS`, `Access-Control` e `callback` em apps, packages e infra não encontrou nada na API. Sem CORS, o navegador não deixa outra origem ler a resposta, e a requisição OPTIONS de verificação prévia não é atendida.
- **Verificação de origem:** `require_same_origin` (`browser.py:17-27`) está nas `dependencies` da rota (`app.py:149-151`). O FastAPI resolve essas dependências antes de `current_user`. Um `Origin` diferente ou `Sec-Fetch-Site: cross-site` recebem 403. Um subdomínio vizinho (`same-site`) também recebe 403, porque o `Origin` dele não bate com o da API.
- **Sem cookie, sem token:** um `fetch` sem credenciais não leva o cookie de sessão e recebe 401 (`auth.py:181`).
- **DNS rebinding:** o cookie tem prefixo `__Host-` e por isso não é enviado ao host do atacante.
- **JSONP:** não existe parâmetro de callback. Um objeto JSON carregado como `<script>` não se torna script legível.
- **Cache:** `no-store` é aplicado na própria rota (`app.py:155`) e pelo middleware, inclusive em respostas de erro 401/403 (`document_routes.py:38-46`). O tratamento do `root_path` só corta em fronteira de segmento.
- **Navegação de nível superior:** o cookie `SameSite=lax` (`auth.py:170`) acompanha esse tipo de navegação, mas ela chega com `Sec-Fetch-Site: cross-site` e recebe 403. Mesmo que passasse, outra origem não conseguiria ler a resposta.

**Derivação HMAC (`auth.py:135-137`, `auth.py:143-145`)**
- O token é `HMAC-SHA256(API_CSRF_SECRET, token bruto da sessão)`. O token da sessão tem 256 bits e vai num cookie HttpOnly. Saber só o token CSRF ou só os digests guardados no banco não permite chegar ao cookie.
- O banco guarda apenas `sha256(HMAC)`, numa coluna `NOT NULL` (`tables.py:28`). Não existe caminho com `None` que provoque `TypeError` ou desvio da verificação.
- O segredo é obrigatório: vazio ou só espaços faz a configuração falhar (`config.py:19-23`, `config.py:72-73`), e ele fica fora do `repr` (`config.py:30`).

**Comparação em tempo constante (`csrf.py:22-33`)**
- A verificação de tamanho (`len > 64`) só revela o comprimento, o que é aceitável.
- O valor enviado é transformado em digest antes da comparação, então as duas comparações `compare_digest` são sempre entre strings ASCII hexadecimais de 64 caracteres. A combinação usa `|` (sem curto-circuito), e as duas comparações são sempre calculadas.

**Sessões antigas (`csrf.py:31`)**
- O valor aceito é o HMAC derivado da própria sessão **ou** o digest gravado na linha dessa mesma sessão, obtida pelo cookie em `csrf.py:20`.
- Um token de outra sessão não corresponde a nenhum dos dois e é recusado.
- Usar um digest do banco como token não funciona, porque o valor enviado é digerido de novo antes da comparação. A compatibilidade não abre caminho de desvio.

**Invalidação**
- No logout, `destroy_token` remove a linha da sessão (`app.py:169`).
- Na troca de senha, todos os `AccessToken` do usuário são apagados (`app.py:222`).
- Nos dois casos, `current_user` e a verificação CSRF passam a dar 401/403. O token derivado depende do token da sessão, então um novo login gera outro valor.
- Trocar o segredo não derruba sessões existentes, porque o digest gravado continua aceito. Isso é coerente com a decisão registrada.

## Limite por dono e prazo de recepção do corpo (`document_routes.py`)

**Admissão sem corrida (`:126-131`)**
- A verificação do dono, a reserva da vaga global sem espera (`acquire(blocking=False)`) e o registro do dono acontecem dentro de um `threading.Lock`, sem nenhum `await`.
- Se a vaga global falhar, o 503 é levantado antes de o dono ser registrado. Não há vazamento.
- Duas requisições do mesmo dono ficam em série: a segunda recebe 429 sem que o corpo seja lido.

**Liberação (`:151-154`)**
- O `finally` remove o dono e libera a vaga, sob a mesma trava, em todos os casos: sucesso, 408, 413, 415, 429, `ClientDisconnect` (que vira 503 por `except Exception`), outra exceção e cancelamento.
- `to_thread.run_sync`, usado em `precheck` e `store`, não abandona a thread quando a requisição é cancelada. A vaga só é liberada depois que a thread termina, então não há excesso de ocupação.

**Prazo (`:135-139`)**
- `fail_after` cobre a leitura inteira do corpo, sem reiniciar a cada bloco.
- Quando o prazo estoura, a resposta é 408 com `no-store` e nada é gravado.
- A recusa por `Content-Length` acima do teto e a validação do nome do arquivo acontecem antes de reservar qualquer vaga. O leitor acumula no máximo teto+1 bytes.

**Negação de serviço:** a mudança não cria nenhuma nova. O limite por dono e o prazo reduzem o que existia antes, quando um corpo lento podia segurar a vaga sem limite de tempo.

## Observações não bloqueantes

1. **Força do segredo não é exigida** (`config.py:19-23`, `config.py:72-73`). Qualquer valor não vazio é aceito, inclusive `x`. O impacto é baixo: mesmo com o segredo conhecido, forjar o token exige o token bruto da sessão. Como reforço, vale exigir um comprimento mínimo (por exemplo, 32 bytes).
2. **Separação de domínio só por convenção** (`auth.py:137`, `limits.py` `attempt_key`). O HMAC não leva um rótulo de contexto, e nada impede configurar `API_CSRF_SECRET` igual a `API_ATTEMPT_KEY_SECRET`, embora a decisão diga que são independentes. Não vejo caminho de exploração, porque as entradas (token aleatório versus e-mail ou rede) não se cruzam e as chaves de tentativa nunca são devolvidas ao cliente. Como reforço: prefixar a mensagem (`b"csrf-v1:"`) e recusar segredos iguais.
3. **Risco que já existia, não introduzido pela T-037** (`app.py:86`, `document_routes.py:129-135`). O orçamento global é de 4 envios por processo. Com 4 contas e corpos lentos, um atacante ocupa as 4 vagas por até 60 s a cada vez. Envios que estouram o prazo não gastam a cota de envios por janela, então o ataque pode ser repetido indefinidamente. O limite por dono e o prazo reduzem, mas não eliminam, esse cenário. Se o humano quiser tratar, as saídas são contar os 408 na cota ou usar um prazo menor.

## Arquivos revisados

`csrf.py`, `auth.py`, `config.py`, `app.py`, `document_routes.py`, além de `browser.py`, `database.py` (TokenDatabase), `limits.py` (`digest`/`attempt_key`), `tables.py` (coluna `csrf_token`), o documento `decisao-csrf.md` e um resumo de `test_api_csrf_recuperacao.py`. Também procurei CORS e callback em apps, packages e infra.