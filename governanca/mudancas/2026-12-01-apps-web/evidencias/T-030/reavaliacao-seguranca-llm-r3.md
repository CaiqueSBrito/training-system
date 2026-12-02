Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit 3887d70, 2026-12-02.

**Veredito: Passou.** Não encontrei nenhum achado de segurança que reprove a rodada. A R2-S3 foi corrigida, e as observações 1, 3 e 4 da R2 também. Tudo vem de leitura estática na HEAD: não executei testes nem payloads, não fiz chamadas de rede e não li `.env`.

## R2-S3: sanitizeNextPath (`apps/web/src/api/client.ts:121-194`)

Controles na ordem em que rodam:
1. **Entrada bruta (`:131-138`):** rejeita caracteres de controle (`\u0000-\u001F`, `\u007F`), `\`, valor que não começa com `/` e valor que começa com `//`.
2. **Primeira resolução (`:144-158`):** resolve com `new URL` e exige a mesma origem. Depois exige que o `pathname` já normalizado não comece com `//` nem com `/\`, não tenha `\` nem controles e esteja na lista de destinos permitidos. Isto fecha a R2-S3.
3. **Versão decodificada (`:159-171`):** aplica as mesmas regras ao `pathname` depois de `decodeURIComponent`. Se a decodificação lançar erro, o valor é rejeitado.
4. **Valor devolvido (`:173-191`):** monta `pathname + search + hash` e resolve de novo, como faz o roteador do Next. Confere outra vez a origem, `//`, `/\` e a lista de destinos.

**Destinos permitidos (`:119-125`):** `/documentos`, `/chat` e `/conta`, cada um sozinho ou seguido de `/`. Isso cobre as páginas reais (`documentos`, `chat`, `conta/senha`). Prefixos parecidos, como `/documentos2` ou `/documentos@x`, são rejeitados.

### Tentativas de contorno

A entrada é o valor depois de `searchParams.get`, que já decodifica o parâmetro uma vez.

| Entrada | Resultado e motivo |
|---|---|
| `/.//x`, `/..//x`, `/a/..//x`, `/a/b/../../..//x` | `pathname` resolvido vira `//x`. Bloqueado em `:150`. |
| `/documentos/..//x` | Também vira `//x`. Bloqueado. |
| `/documentos/.//x` | Vira `/documentos//x`, um caminho interno com barra dupla no meio. A origem continua a mesma. Seguro. |
| `/%2e//x`, `/a/%2e%2e//x` | O parser WHATWG trata `%2e` como ponto, então vira `//x`. Bloqueado. |
| `/%2F%2Fx` | Fica fora da lista de destinos, e a versão decodificada começa com `//`. Bloqueado. |
| `/documentos/%2F%2Fx` | O valor devolvido continua codificado, e o navegador o trata como segmento literal. Interno. |
| `%5C`, `/%5Cx`, `\` em qualquer posição | Barrados pela checagem de `\` na entrada (`:134`) ou na versão decodificada (`:163-164`). |
| Duplo encoding (`%252F`, `%252e`) | Decodificado uma vez só, vira `%2F` ou `%2e` literal dentro de um prefixo permitido. Ainda é caminho interno. |
| Tab, CR, LF, NUL, mesmo codificados como `%09`, `%0d` ou `%0a` | Chegam como caracteres reais e o filtro de controles os rejeita (`:132`) antes que o parser os remova. |
| Barra Unicode (`／` U+FF0F, `∕` U+2215) | Ficam codificadas em porcentagem, não viram separador e caem fora da lista de destinos. Bloqueado. |
| `/@evil.com`, `/documentos@evil.com` | Bloqueados pela lista de destinos. |
| `/documentos?x=//evil`, `/documentos#//evil` | A busca e o fragmento não mudam a origem, porque o caminho começa com uma barra só. Confirmado de novo em `:181-190`. |
| `javascript:`, `https://…`, espaço inicial, NBSP inicial | Não começam com `/`. Bloqueados. |

**Uso em LoginForm (`apps/web/src/components/auth/LoginForm.tsx:66-67`):** `router.replace` recebe só a saída de `sanitizeNextPath`, que é um caminho de mesma origem dentro da lista ou `/documentos`. O `proximo` montado por `ProtectedShell.tsx:43` passa pelo mesmo filtro.

**Testes de regressão:** `apps/web/tests/regressao-t030.test.tsx:75-114` agora inclui `/.//`, `/..//`, `/a/%2e%2e//`, `%2F`, `%5C`, tab, CR/LF, NUL, `/externo` e `/documentos2`, e também confere os destinos internos que devem ser preservados. `apps/web/e2e/regressao-t030.spec.ts:81` usa `/a/..//`. Não rodei nenhum desses testes.

## Observações anteriores

| Item | Resultado | Evidência |
|---|---|---|
| Obs. 1: reescrita `/api` em `next.config.ts` | **Passou** | `apps/web/next.config.ts:25-34` tem só `headers()`, sem `rewrites`. A CSP e os cabeçalhos de segurança continuam iguais (`:5-23`). |
| Obs. 3: espera por `drain` em `route.ts` | **Passou** | `apps/web/src/app/api/[...path]/route.ts:253-265` espera por `drain`, `close` ou `error` e remove os três ouvintes. Em seguida, `:247-250` cancela a leitura se a conexão com a API foi destruída. |
| Obs. 4: `403` em ChangePasswordForm | **Passou** | `apps/web/src/components/auth/ChangePasswordForm.tsx:59-63`: o `403` agora renova o CSRF e mostra "Não foi possível validar a solicitação", sem limpar a sessão nem redirecionar. Só o `401` (`:53-57`) leva a `/entrar?sessao_expirada=1`. |

## Nota sem impacto de segurança

`/conta` exato está na lista (`client.ts:119`), mas só existe a página `/conta/senha`. Com `proximo=/conta`, o usuário cai num 404 interno. Não é achado de segurança. Se quiser evitar o 404, basta trocar o item da lista por `/conta/senha`.

## O que revisei

- `apps/web/src/api/client.ts`, a função `sanitizeNextPath` inteira e a lista de destinos.
- `apps/web/src/components/auth/LoginForm.tsx:49-83` e todos os `router.replace`/`push` em `apps/web/src`.
- `apps/web/src/components/auth/ChangePasswordForm.tsx:32-78`.
- `apps/web/next.config.ts`.
- `apps/web/src/app/api/[...path]/route.ts:209-303`.
- As páginas em `apps/web/src/app`.
- A cobertura de redirecionamento em `tests/regressao-t030.test.tsx` e `e2e/regressao-t030.spec.ts`.

**Achados:** nenhum.