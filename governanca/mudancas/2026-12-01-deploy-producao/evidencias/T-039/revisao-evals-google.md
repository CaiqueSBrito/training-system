# Revisão `google` do escopo pontual em `evals/` — T-039

Revisor: `google` (worker Orca `task_4269f0e70811`, dispatch `ctx_a2ddd4e36f35`) | Data: 2026-12-02  
Commit revisado: `6fb4910` (`evals/runner_geracao.py:1404-1407`, `evals/runner_ressalvas.py:1664-1666`)  
Referência lida: `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-039/escopo-evals.txt`, `packages/llm/src/training_llm/retry.py`.  
Escopo: revisão estática somente leitura (sem testes, sem commit e sem editar outros arquivos).

## Veredito

**Aprovado.** O diff em `evals/` no commit `6fb4910` coincide integralmente com `escopo-evals.txt`, altera exclusivamente a política de retry para `RetryPolicy(attempts=1)` nos dois únicos pontos de configuração real dos runners, preserva a execução única das avaliações e não modifica datasets, modelos, prompts, limiares ou manifestos.

## Conferência arquivo:linha

| Item conferido | Evidência (`arquivo:linha`) | Status |
| --- | --- | --- |
| **Fidelidade ao escopo registrado** | `git show 6fb4910 -- evals/` coincide exatamente com `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-039/escopo-evals.txt`: apenas `evals/runner_geracao.py` (+4/-1) e `evals/runner_ressalvas.py` (+3/-1) foram alterados sob `evals/`. | Conforme |
| **`evals/runner_geracao.py:1404-1407`** | Substitui `GenerationService(GenerationSettings.from_env(args.env_file))` por `replace(..., retry=RetryPolicy(attempts=1))` no comando `calibrar-juiz`, único ponto do arquivo que instancia `GenerationSettings`. | Conforme |
| **`evals/runner_ressalvas.py:1664-1666`** | Acrescenta `retry=RetryPolicy(attempts=1)` ao `replace(base_settings, qdrant_url=qdrant_url, ...)` em `_disposable_evaluation_sandbox`, único ponto do arquivo que instancia `ModelSettings`. | Conforme |
| **Preservação de execução única** | `packages/llm/src/training_llm/retry.py:17-25,48-50` valida `1 <= attempts <= 10` e repassa `attempts=1` a `types.HttpRetryOptions(attempts=self.attempts, ...)`, mantendo tentativa única (sem retentativas automáticas) nas avaliações. | Conforme |
| **Integridade de datasets, modelos, prompts, limiares e manifestos** | `git show 6fb4910 --stat` confirma nenhuma alteração em datasets, modelos, prompts, limiares, manifestos ou casos de teste de `evals/`. | Conforme |

## Achados

Nenhum achado.
