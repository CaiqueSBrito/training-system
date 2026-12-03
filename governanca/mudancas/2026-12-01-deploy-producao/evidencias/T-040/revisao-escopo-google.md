# Revisão `google` (dono de `packages/observability`) do escopo pontual — T-040

Revisor: `google` (papel `avaliacao-observabilidade`, dono de `packages/observability`; worker Orca `task_f62f174f8480`, dispatch `ctx_a89d4ad7e0db`) | Data: 2026-12-03  
Commits revisados: `47e52af` e `30bf77e` (autor `openai`), em `packages/observability/src/training_observability/{production.py,setup.py,__init__.py}`.  
Referências lidas: `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-040/escopo-observability.txt`, `docs/adr/0005-observabilidade-langfuse-otel.md` e `packages/observability/src/training_observability/config.py`.  
Escopo: revisão estática somente leitura (sem testes, sem commit e sem editar outros arquivos).

## Veredito

**Aprovado.** O escopo pontual em `packages/observability` é mínimo, limpo e aderente à autorização registrada em `escopo-observability.txt` e à emenda da ADR-0005.

## Conferência ponto a ponto

| Critério | Evidência (`arquivo:linha`) | Status |
| --- | --- | --- |
| **Helper único com Langfuse ligado × desligado** | `packages/observability/src/training_observability/production.py:12-41` (reexportado em `__init__.py:3,28`): ativa o Langfuse quando qualquer uma das credenciais (`LANGFUSE_PUBLIC_KEY` ou `LANGFUSE_SECRET_KEY`) tem valor não vazio (`:20-21`), chamando `configure_observability(..., set_global_tracer_provider=False, adk_trace_config=...)` e encerrando `handle.shutdown()` no `finally` (`:22-35`); quando ambas ausentes/vazias (mesmo com `LANGFUSE_HOST` definido), devolve `TracerProvider()` sem exportador e encerra `provider.shutdown()` no `finally` (`:36-41`). Configuração parcial (só uma chave ou sem host) falha em `ObservabilityConfig.from_env` (`config.py:59-73`). | Conforme |
| **Padrão de `configure_observability` e casos congelados preservados** | `setup.py:45,61-62` (`instrument_google_adk`) e `:241,292` (`configure_observability`) adicionam apenas parâmetros opcionais com padrão `None`, só passando `config=trace_config` ao `GoogleADKInstrumentor` quando informado; `set_global_tracer_provider=True` permanece inalterado. `git diff 47e52af^..30bf77e -- packages/observability/` confirma zero alterações em `packages/observability/tests/` (casos congelados intactos). | Conforme |
| **`TraceConfig` de produção × emenda da ADR-0005** | `production.py:26-30` configura `TraceConfig(hide_inputs=True, hide_outputs=True, hide_llm_invocation_parameters=True)`. Cumpre a emenda de 2026-12-02 da ADR-0005 (`hide_inputs=True, hide_outputs=True`) e reforça a minimização ao ocultar também `llm.invocation_parameters` (onde o ADK pode incluir `system_instruction`), preservando spans, hierarquia, tempos, versões de prompt e atributos de etapa. | Conforme |
| **Ausência de segredo em atributo ou log** | `production.py` não emite logs nem grava atributos manuais com valores de ambiente; `setup.py` só propaga `TraceConfig`; `ObservabilityConfigError` (`config.py:34-41`) lista apenas nomes de variáveis ausentes e `ObservabilityConfig.__repr__` (`config.py:90-96`) mascara `secret_key='***'`. | Conforme |

## Achados

Nenhum achado bloqueante.

- **Nota menor (não bloqueante):** `production.py:29` inclui `hide_llm_invocation_parameters=True` além de `hide_inputs=True` e `hide_outputs=True`. O comportamento é estritamente mais protetivo e alinhado ao objetivo da emenda da ADR-0005 (evitar envio de `system_instruction`/conteúdo de prompt ao Langfuse); fica apenas como nota caso a coordenação deseje mencionar explicitamente o terceiro parâmetro na emenda documental.
