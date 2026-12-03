# Revisão `google` do escopo pontual em `packages/contracts` — T-045

Revisor: `google` (worker Orca `task_9f83601adef7`, dispatch `ctx_782fb3e2fabe`) | Data: 2026-12-03  
Commit revisado: `61d8d83` (`packages/contracts/src/training_contracts/geracao.py`, autor `openai`).  
Referências lidas: `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-045/escopo-contracts.txt`, `packages/generation/src/training_generation/settings.py`, `apps/api/tests/test_openapi_contratos.py`, `apps/web/package.json`, `apps/web/scripts/check-openapi.mjs` e `apps/web/openapi.json`.  
Escopo: revisão estática somente leitura (sem testes, sem commit e sem editar outros arquivos).

## Veredito

**Aprovado quanto ao trecho em `packages/contracts/src/training_contracts/geracao.py`, com ressalva operacional obrigatória para `apps/web`:** o acréscimo de `max_length` altera o OpenAPI emitido por `apps/api` (`maxLength` em `Citation`, `Flashcard` e `Question`) e **quebra o `prebuild` da `apps/web`** (`apps/web/scripts/check-openapi.mjs`) até o papel `frontend` regerar `apps/web/openapi.json` (`npm run openapi:generate`).

## Conferência ponto a ponto

| Critério | Evidência (`arquivo:linha`) | Status |
| --- | --- | --- |
| **Fidelidade ao escopo autorizado** | `git show 61d8d83 -- packages/contracts/` altera somente `packages/contracts/src/training_contracts/geracao.py` (`:42,67-68,81-82,84`): `Citation.evidence=1000`, `Flashcard.front=2000`, `Flashcard.back=4000`, `Question.stem=2000`, `Question.options[]=1000`, `Question.explanation=4000`. Exatamente o registrado em `escopo-contracts.txt:3-6`, sem tocar `ContextChunk`, `TextoNaoVazio`, prompts, modelos ou dependências. | Conforme |
| **Casos congelados de contratos** | `git show 61d8d83 --stat` confirma zero alterações em `packages/contracts/tests/`. | Conforme |
| **Coerência com `max_output_tokens` de E8** | `packages/generation/src/training_generation/settings.py:149,186-187` define `max_item_output_tokens = 2048` (`E8 = max_items * 2048` tokens). Os tetos de caracteres em `geracao.py` (6 000+ chars por flashcard; ~10 000+ chars por questão de 4 alternativas) são folgados para itens legítimos em português (~3–4 chars/token) e atuam corretamente como defesa em profundidade por campo contra despejos patológicos (OWASP LLM10), sem truncar saídas válidas antes do orçamento de tokens. | Conforme |
| **Compatibilidade com `apps/api`** | `apps/api/tests/test_openapi_contratos.py:29-42` gera `app.openapi()` dinamicamente a partir dos mesmos modelos Pydantic (`ChatResponse`, `ItemLineage`); não há snapshot estático na API. | Conforme |
| **Compatibilidade com `apps/web` e guarda de OpenAPI** | `apps/web/openapi.json:201-206,425-447,680-720` **não** contém `"maxLength"` em `Citation.evidence`, `Flashcard.{front,back}` e `Question.{stem,options.items,explanation}`. Como `apps/web/package.json:8` executa `"prebuild": "node scripts/check-openapi.mjs"` e `check-openapi.mjs:56-64` compara o JSON canônico exato com `app.openapi()`, **o build da `apps/web` falhará com `Erro (WEB-TIP-001)`** até `apps/web/openapi.json` ser atualizado pelo papel `frontend`. Os tipos TypeScript em `src/api/schema.d.ts` não quebram (`maxLength` mantém tipo `string`). | **Requer sincronização no `frontend`** |

## Achados

1. **Ressalva operacional (bloqueia build/CI de `apps/web` até sincronização) — `apps/web/openapi.json:201-206,425-447,680-720` × `apps/web/scripts/check-openapi.mjs:56-64`:** o `max_length` em `geracao.py` passa a emitir `"maxLength"` no OpenAPI da `apps/api`, gerando divergência com o `apps/web/openapi.json` versionado e fazendo `prebuild` (`npm run build` / `npm run openapi:check`) sair com código 1. **Ação necessária:** despachar o papel `frontend` para executar `npm run openapi:generate` em `apps/web/` (e revisar o diff em `openapi.json`/`schema.d.ts`).
2. **Nota menor (não bloqueante) — `packages/contracts/src/training_contracts/geracao.py:45,82`:** `Question.options` e `Citations` limitam o tamanho de cada string (`1000`), mas não têm `max_length` no número de elementos da lista; na prática o orçamento de tokens de E8 (`max_item_output_tokens`) já limita o tamanho total do lote.
