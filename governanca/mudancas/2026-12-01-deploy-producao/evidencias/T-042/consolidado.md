# T-042 — Consolidado da revisão OWASP

Três revisões somente leitura do subagente `security-reviewer` (papel `seguranca-llm`, provedor anthropic, que não construiu o código), em 2026-12-03: `owasp-top10.md`, `owasp-asvs-l2.md` e `owasp-llm-top10.md`. Nenhum achado crítico ou alto. Nenhuma regressão das correções anteriores.

## Achados únicos (sobreposições unidas)

| ID | Severidade | Referências | Achado | Decisão | Dono |
| --- | --- | --- | --- | --- | --- |
| C1 | Média | OT-1, ASVS-03 | Sem eventos de segurança (login, falha, 429, CSRF, 401/403, troca de senha, logout) e sem log de acesso | Corrigir: log de segurança estruturado sem dado pessoal (HMAC das chaves) e log do Caddy com filtro de `Cookie`, `Set-Cookie`, `X-CSRF-Token`, `X-File-Name`; retenção e limiar de alerta no runbook | rag-backend (api) + avaliacao-observabilidade (Caddy, runbook) |
| C2 | Média | ASVS-04 | O titular não consegue apagar documentos nem a conta (LGPD art. 18) | Corrigir: `DELETE /documents/{id}` e `DELETE /users/me` com CSRF e reautenticação, em cascata (linhagem, Qdrant, jobs); runbook explica a expiração nos backups | rag-backend + frontend |
| C3 | Média | ASVS-01 | Senhas comuns aceitas | Corrigir sem dependência nova: lista embarcada das senhas mais comuns mais palavras do contexto (A7 tinha sido adiado pelo humano; a delegação de 2026-12-01 o retoma) | rag-backend |
| C4 | Média | ASVS-02 | Sem MFA | Risco aceito por delegação e registrado em ADR: v1 sem segundo fator, mitigado por limites de tentativa, senha forte e revogação de sessões; TOTP exige dependência nova e fica para o humano | arquiteto |
| C5 | Baixa | OT-2, ASVS-08 | Sem varredura de vulnerabilidades; data de corte do npm fixa | Corrigir: `osv-scanner` (via action fixada por SHA) e varredura de imagens no CI; data do `.npmrc` atualizada por rotina documentada | avaliacao-observabilidade (CI) |
| C6 | Baixa | OT-3 | Deploy por tag mutável, sem assinatura nem proveniência; `build:` no compose de produção | Corrigir: deploy por digest, `provenance` e `sbom` no build, `build:` só num override de desenvolvimento | avaliacao-observabilidade |
| C7 | Baixa | LLM-T042-01 | Sem limite de tokens de saída | Corrigir: `max_output_tokens` por etapa e `max_length` nos campos de texto; `MAX_TOKENS` vira erro fechado | rag-backend + arquiteto (contratos) |
| C8 | Baixa | ASVS-06 | Não dá para encerrar as outras sessões | Corrigir: `POST /auth/logout-all` com CSRF | rag-backend + frontend |
| C9 | Baixa | ASVS-05, OT-4 | HSTS sem `includeSubDomains`; `openapi_url` ainda servido pela api | Corrigir `openapi_url=None` com `/healthz` dedicado; `includeSubDomains` fica para o humano depois de escolher o domínio | rag-backend + infra |
| C10 | Baixa | ASVS-07 | Postgres e Qdrant sem TLS na rede interna | Risco aceito por delegação e registrado em ADR: redes `internal` num host único | arquiteto |
| C11 | Informativa | ASVS-09 | Enumeração de contas pelo cadastro | Já aceito na ADR-0017 (item 9); sem ação | — |

Riscos já registrados que seguem abertos: B11 (CSP com `unsafe-inline`), N1/R7-1 (equidade por dono, embeddings repetidos), I1/I2 (credenciais no processo filho), conferência da chave pelo UID 70 antes do `down`, 408 fora da cota.
