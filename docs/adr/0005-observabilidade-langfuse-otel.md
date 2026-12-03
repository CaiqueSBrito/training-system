# ADR-0005 — Observabilidade com Langfuse via OpenTelemetry

Estado: **Aceita** (humano, 2026-11-24). Emendada em 2026-12-02 (mascaramento de conteúdo nos traces em produção; por delegação do humano, T-040).

## Decisão

- **Langfuse** self-hosted. Componentes exigidos pelo Langfuse: web, worker, PostgreSQL, ClickHouse, Redis/Valkey e armazenamento S3/blob.
- Spans do ADK via **`openinference-instrumentation-google-adk`** (`GoogleADKInstrumentor`) → OpenTelemetry → Langfuse; etapas determinísticas com spans manuais.
- Um trace por mensagem do chat (`chat_turn`), com um span por etapa E1–E12; `user_id` e `session_id` preenchidos.
- Prompts (classificador, pedagógico, geração, juízes, rubrica) ficam na gestão de prompts do Langfuse, com labels; cada span registra a versão do prompt usada.
- Scores no trace: vereditos dos juízes, taxas de aprovação, RAGAS por amostragem e feedback do usuário.

## Consequências

- A exportação OTel é assíncrona: o Langfuse fora do ar não derruba o chat.
- A linhagem de negócio (item → chunk → documento) **não** depende do Langfuse; ela é gravada pela aplicação (arquitetura §7), e o trace só a referencia pelo `trace_id`.
- O mascaramento de conteúdo nos traces em produção está em aberto.
  > **Emenda de 2026-12-02** (por delegação do humano, registrada em `governanca/mudancas/2026-12-01-deploy-producao/tarefas/T-040.md`). **Motivo**: com a configuração padrão, o `GoogleADKInstrumentor` grava o pedido completo em `input.value` e o texto gerado em `output.value`, o que leva ao Langfuse trechos dos documentos do usuário; isso não é necessário para a finalidade da observabilidade e contraria a minimização de dados (LGPD, art. 6º, III). **O que muda**: em produção, o instrumentor do ADK é configurado com `TraceConfig(hide_inputs=True, hide_outputs=True)` do OpenInference, e o conteúdo de entrada e saída deixa de ir para os spans. **O que continua**: spans, hierarquia, tempos, versões de prompt e atributos de etapa seguem registrados; fora da produção vale o padrão atual, sem mascaramento. Sem dependência nova: o `TraceConfig` vem de `openinference-instrumentation`, já instalado como dependência de `openinference-instrumentation-google-adk`. **Complemento de 2026-12-03** (por delegação do humano, registrado na mesma tarefa; achado A1 da revisão anthropic da T-040, `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-040/revisao-anthropic.md`): o `TraceConfig` de produção passa a ser `TraceConfig(hide_inputs=True, hide_outputs=True, hide_llm_invocation_parameters=True)`, porque o span `call_llm` ainda exportava o prompt de sistema completo em `llm.invocation_parameters`, e o prompt de sistema da E8 leva trechos dos documentos do usuário; vale a mesma minimização (LGPD, art. 6º, III). O que continua e o padrão fora da produção ficam como acima. O item fica fechado; o texto acima fica como registro da decisão original.
