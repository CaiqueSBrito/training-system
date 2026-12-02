# Revisão de documentação `google` — T-037 R2

Revisor: `google` (worker Orca `task_ac9df3be9a4a`, dispatch `ctx_fe773749d71c`) | Data: 2026-12-02  
Alteração revisada: arquiteto fallback `openai` (`ctx_a1b853b7959a`) em `docs/adr/0017-autenticacao-propria.md:31` e `governanca/mudancas/2026-12-01-deploy-producao/design.md:87`.  
Escopo: revisão somente leitura de documentação contra `apps/api` e `governanca/mudancas/2026-12-01-apps-web/evidencias/T-037/reavaliacao-anthropic-r2.md`. Sem testes, build, lint, gates ou commit.

## Veredito

**Aprovado.** As duas alterações refletem com precisão o código atual de `apps/api` e encerram as duas pendências menores de documentação registradas em `reavaliacao-anthropic-r2.md:46-47`.

## Conferência arquivo:linha

| Alteração revisada | Evidência no código / R2 | Resultado |
| --- | --- | --- |
| `docs/adr/0017-autenticacao-propria.md:31` — HMAC-SHA256 sobre `b"csrf-v1:" + token bruto da sessão`, em hexadecimal (64 caracteres) | `apps/api/src/training_api/auth.py:135-137` (`hmac.new(secret.encode(), b'csrf-v1:' + token.encode(), 'sha256').hexdigest()`) | Conforme |
| `docs/adr/0017-autenticacao-propria.md:31` — `GET /auth/csrf` exige sessão válida, aplica verificação de origem, devolve só `csrf_token`, sem criar/alterar cookie, sessão ou token | `apps/api/src/training_api/app.py:149-157` (`Depends(require_same_origin)`, `Depends(current_user)`, `cache-control: no-store`, `CsrfResponse(csrf_token=...)`) | Conforme |
| `docs/adr/0017-autenticacao-propria.md:31` — `API_CSRF_SECRET` obrigatório, mínimo de 32 bytes UTF-8, distinto de `API_ATTEMPT_KEY_SECRET`, já validados pela aplicação | `apps/api/src/training_api/config.py:81-86` (`len(self.csrf_secret.encode('utf-8')) < 32` e `secrets.compare_digest(self.csrf_secret.encode(), self.attempt_key_secret.encode())`) | Conforme |
| `docs/adr/0017-autenticacao-propria.md:31` — validação aceita derivado `csrf-v1:`; token antigo (aleatório ou HMAC sem rótulo) só é aceito pelo digest SHA-256 guardado na própria sessão, sem aceitar HMAC sem rótulo no caminho de derivação nem tokens de outra sessão | `apps/api/src/training_api/csrf.py:26-33` (`derived_valid` só via `session_csrf`; `stored_valid` contra `token.csrf_token` da própria linha; `derived_valid \| stored_valid`); coerente com `reavaliacao-anthropic-r2.md:40-42` | Conforme |
| `governanca/mudancas/2026-12-01-deploy-producao/design.md:87` — remove texto desatualizado ("hoje só recusa valor ausente ou vazio") e registra que a aplicação já exige o segredo, valida mínimo de 32 bytes UTF-8 e recusa igualdade com `API_ATTEMPT_KEY_SECRET`, mantendo o papel do runbook (T-035) e da verificação sem impressão de valores (T-033) | `apps/api/src/training_api/config.py:81-86`, `governanca/mudancas/2026-12-01-deploy-producao/design.md:79` e `reavaliacao-anthropic-r2.md:47` | Conforme |

## Achados

Nenhum achado.
