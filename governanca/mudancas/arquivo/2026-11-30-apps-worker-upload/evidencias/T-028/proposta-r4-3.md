# T-028 — proposta para R4-3: orçamento integral e classificação de falhas

Autor: openai, papel arquiteto em fallback autorizado pela coordenação, dispatch `ctx_ad0f632d2c56`.
Estado: **proposta; decisão semântica pendente**. Este documento não altera design, ADR, spec, casos, frontmatter ou código, nem concede gate.

Recomendação: manter, neste corte, o subprocesso e o orçamento da ingestão inteira, mas deixar de interpretar um estouro desse orçamento como prova de arquivo inválido. A menor correção segura é ajustar a classificação interna do supervisor e explicitar o alcance dos limites no design após decisão, sem mover o parse ou elevar os tetos. Isolar apenas o parse, sem credenciais, é uma alternativa maior que merece mudança própria.

## Evidência e problema atual

Fontes locais lidas:

- `../../design.md`, §§5–7, 10–11: falhas de conteúdo versus falhas transitórias, oito tentativas, reconciliação limitada e texto que descreve o filho como sendo do parse.
- `reavaliacao-anthropic-r4.md`, R4-3 (linhas 103–117): CPU e prazo atingem a ingestão inteira; documento legítimo ou provedor lento pode terminar como `recusado/arquivo_invalido`; morte do filho deixa reserva até vencer a lease.
- `reavaliacao-anthropic-r5.md`, tabela dos achados da R4 (linha 34): R4-3 continua aberto e requer decisão; a calibração descrita nessa revisão cobre fixtures pequenas.
- `classificacao-erros.md`, linha de `ResourceRejected` e decisão R4: a classificação atual é uma escolha explícita de orçamento, que esta proposta pede reconsiderar; não é alterada silenciosamente.
- `apps/worker/src/training_worker/{isolation,jobs,config}.py` e `packages/ingestion/src/training_ingestion/{core,protocol}.py`, inspeção estática do snapshot local.

Hoje `run_bounded` supervisiona `ingest_child`, que cria clientes de modelo, Postgres e Qdrant e executa `Ingestor.ingest` completo: reserva, parse/adaptação, chunking, juiz de injeção, embeddings, persistência e indexação. Os padrões `WORKER_CPU_SECONDS=300` e `WORKER_WALL_SECONDS=600` cobrem esse conjunto, inclusive inicialização e finalização no filho. CPU mede consumo de CPU; o prazo também inclui espera por rede. O timeout interno da Docling (`WORKER_DOCUMENT_TIMEOUT=300`) é outro mecanismo, não o prazo de toda a ingestão.

Prazo excedido, saída anormal, resposta ausente ou inválida e indicação de recurso convergem para `ResourceRejected`; `classificar_falha` o converte em `recusado/arquivo_invalido`, sem retry. Esse evento não informa em qual fase ocorreu nem demonstra corrupção do documento. Atingir 600 s esperando modelos/indexação ou 300 s de CPU acumulada pode ocorrer com entrada válida. Não há medição aqui que prove suporte ao máximo configurado de 1000 páginas dentro desses tetos.

A proposta trata a classificação do supervisor. Existe limitação adjacente: `DoclingParser.parse` encapsula exceções amplamente como `falha_no_parse`, e conversão incompleta também recebe esse código. Portanto, corrigir `ResourceRejected` não demonstra que toda falha ambiental originada dentro da Docling já está distinguida de erro de conteúdo. Essa distinção requer análise e casos próprios pelo dono da ingestão; não se deve anunciar correção universal de classificação.

## Alternativas

| Aspecto | A — manter orçamento integral, com classificação explícita | B — isolar somente parse, sem credenciais |
| --- | --- | --- |
| Fronteira | Mantém `Ingestor.ingest` completo no filho; documenta CPU/prazo como orçamento total | Filho executa apenas conversão/adaptação; pai mantém reserva, chunking, modelos, banco e índice |
| Tratamento do prazo | Timeout do orçamento total vira falha de execução, sem alegar documento inválido ou indisponibilidade comprovada de fornecedor | Timeout posterior ao parse usa política de infraestrutura; estouro no parse também distingue orçamento de evidência de arquivo corrompido |
| Segurança e contenção | Preserva limites e encerramento do filho; ele continua tendo credenciais e acesso aos serviços | Reduz exposição de credenciais ao parser; exige ambiente limpo antes do bootstrap, sem `.env`, URL de banco ou clientes no filho; isso sozinho não constitui sandbox de rede/disco |
| Interface | Resultado atual versão/contagem e IPC pequeno podem permanecer; somente códigos fechados de falha mudam | Precisa transportar `ParsedDocument` ou representação equivalente, com validação, tamanho limitado e fidelidade de texto/spans/proveniência; o IPC atual de 16 KiB não serve como limite arbitrário para esse resultado |
| Recursos depois do parse | Continuam sob orçamento do filho, além dos limites dos clientes | Precisam de limites próprios de prazo, memória e concorrência; mover ao pai sem substituí-los retira contenção hoje existente |
| Reserva e publicação | Mantém protocolo, retomada e fencing existentes | Deve manter parse sob a geração/lease correta e impedir publicação de resultado de filho obsoleto; retomada e idempotência precisam ser reprovas |
| Custo e risco | Menor mudança em worker e documentação; não resolve acesso do parser às credenciais | Refatoração em worker e ingestão; risco de alterar contrato interno, uso de memória, caminhos de erro e determinismo da adaptação |

Manter A com a classificação atual, apenas acrescentando texto ao runbook, não atende ao objetivo: continuaria atribuindo ao arquivo uma falha ambiental ou indeterminada. A recomendação é A com a mudança semântica proposta abaixo, sujeita à decisão.

## Semântica mínima recomendada, ainda não autorizada por este documento

Separar os motivos internos do supervisor por códigos fechados, sem mensagens de exceção, texto do documento ou traceback. Não inferir fase nem causa de fornecedor a partir do sinal ou do simples vencimento do cronômetro.

| Evento observado | Tratamento proposto | Estado/motivo visível |
| --- | --- | --- |
| Supervisor confirma vencimento do prazo integral | Categoria `timeout`, transitória, na política existente de tentativas | Enquanto houver tentativas: `processando`, bytes mantidos; ao esgotar: `falhou/indisponibilidade_temporaria` |
| Exaustão de CPU, memória ou tamanho de arquivo do processo integral | Falha de capacidade/execução, definitiva neste corte, sem retry automático só por esse sinal | `falhou/erro_interno`; não `arquivo_invalido` |
| Morte sem diagnóstico, resposta ausente, IPC inválido ou falha do supervisor | Falha interna, definitiva; não presumir OOM, ataque ou erro do documento | `falhou/erro_interno` |
| Erro de infraestrutura reconhecido na ingestão, inclusive depois do parse | Preservar categoria e flag da tabela vigente, com retry apenas quando explicitamente transitório | Política vigente: `processando` e bytes mantidos; esgotado, `falhou/indisponibilidade_temporaria`; configuração/bug definitivo, `falhou/erro_interno` |
| Evidência específica de conteúdo inválido, por exemplo CRC inválido | Preservar recusa específica existente | `recusado/arquivo_invalido` |

O motivo público `indisponibilidade_temporaria` ao esgotar o timeout segue o vocabulário atual; a categoria interna registra timeout do orçamento total, sem afirmar que um fornecedor esteve indisponível. Se a decisão for não repetir um vencimento integral por custo/equidade, a variante mínima é classificá-lo como `falhou/erro_interno`, definitivo. Ambas evitam acusar o arquivo; a escolha entre retry limitado e falha definitiva é parte da decisão semântica pendente. Recomenda-se o retry limitado para o prazo por coerência com `TimeoutError` e a tabela existente, mantendo CPU/memória/FSIZE definitivos para não repetir trabalho caro sem indício transitório.

Não criar novos estados, motivos públicos, migrações, dependências ou modelos. Os códigos internos não devem ser persistidos em campos restritos por CHECK sem conferir o esquema; usar as categorias existentes `timeout`/`internal` no caminho que grava auditoria. Preservar a precedência de erros de conteúdo comprovados e a regra de que bugs não se tornam transitórios por omissão.

## Impactos e condições de implementação futura

- **Escopo e dono:** `rag-backend` em `apps/worker` para separar as saídas do supervisor e ajustar a classificação; `packages/ingestion` somente se a distinção dos erros da Docling ou a alternativa B for autorizada. `arquiteto` propõe a atualização do design e confere interfaces; `orquestrador` registra decisão, escopo e casos necessários. Nenhuma implementação está autorizada por esta proposta.
- **Persistência:** preservar `touch`/`finish` cercados por `(job_id, attempt)`; transitórias mantêm bytes e terminais apagam bytes na mesma transação. Timeout com filho morto pode deixar a reserva ativa até a lease de 900 s vencer; novas tentativas podem observar `IngestionBusy`. Não liberar reserva pela força nem contornar fencing para acelerar a retomada.
- **Custo/equidade:** timeout repetido pode repetir parse e chamadas de modelo. Manter oito execuções por job, backoff existente e até três reenfileiramentos pela reconciliação, sem adicionar laço ou reiniciar contadores. Não prometer oito processamentos úteis: espera pela reserva consome tentativas. Não atribuir suporte ao documento máximo sem medição própria.
- **Limites:** não elevar CPU/prazo/memória nem remover contenção. `RLIMIT_DATA`/`RLIMIT_AS` do filho não garantem memória agregada do host; cgroup/container permanece necessário. A alternativa B precisaria recompor contenção no pós-parse antes de retirar o orçamento integral.
- **Casos futuros, antes de código e após decisão:** prazo do supervisor com etapa posterior lenta; CPU/recurso e morte sem diagnóstico sem culpar o arquivo; falha real de formato preservada; manutenção de bytes e fencing nas tentativas; esgotamento; retomada após lease. Dublês só em testes; provas de serviço não usam resposta falsa. Casos congelados não devem ser alterados sem autorização registrada.
- **Revisão:** google para arquitetura; revisão técnica do código por provedor distinto do executor efetivo, além de `seguranca-llm` para IPC, classificação, repetição e contenção. O coordenador determina a sequência sem usar a autoria desta proposta como revisão independente.

## Decisão pendente e evidência desta entrega

A coordenação deve decidir entre A com a classificação proposta (recomendação), sua variante sem retry do prazo e B com ampliação de escopo. Depois, registrar a semântica escolhida no design/tabela de erros e despachar o papel dono com casos autorizados. R4-3 permanece aberto até decisão e implementação/prova correspondentes; este texto não transforma a ressalva em aceite.

| Verificação | Status | Motivo |
| --- | --- | --- |
| Testes, lint, build e execução de payload | Não executado | Entrega restrita a proposta documental |
| Chamadas pagas ou a modelos | Não executado | Proibidas no despacho; análise apenas de arquivos locais |
| Implementação e medição do orçamento máximo | Não executado | Fora do escopo, dependem da decisão |
| Revisão independente e gates | Não executado | Pendentes; autor não aprova sua própria proposta |
