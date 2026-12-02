---
id: 2026-11-30-apps-worker-upload
titulo: apps/worker com Procrastinate e envio de documentos pela API
trilha: padrao
estado: concluida
aprovacao: { por: humano, em: 2026-11-30, palavras: "aprovo, porém, só documente" }
---

## Por quê

O chat pela API (mudança `2026-11-26-apps-api-autenticacao`) só consulta documentos que já foram ingeridos pela CLI ou por script, com o `owner_id` informado à mão. Um usuário autenticado ainda não consegue enviar o próprio material. A ingestão leva de segundos a minutos (Docling, verificação de injeção, embeddings, Qdrant) e por isso não cabe numa requisição HTTP: a ADR-0012 decidiu a fila Procrastinate no Postgres da aplicação e a `apps/worker`, e a mudança `2026-11-24-arquitetura-aplicacao` registrou ARQ-JOB-001 (jobs duráveis), ainda sem implementação.

## O que muda

1. **`apps/worker`** (novo membro do workspace, adaptador fino, ADR-0010): worker Procrastinate que executa o job de ingestão chamando a ingestão existente (`training_ingestion`), sem mudar parse, chunking, verificação de injeção, embeddings nem indexação.
2. **Fila Procrastinate** no Postgres da aplicação (ADR-0012): esquema da fila aplicado junto das migrações da linhagem; tentativas limitadas; o job sobrevive a reinício do worker (ARQ-JOB-001).
3. **API de documentos** na `apps/api`, com o `owner_id` só da sessão e CSRF nos métodos que alteram estado:
   - `POST /documents`: envio de um arquivo (PDF, DOCX ou Markdown, ING-FMT-001) com limite de tamanho, recusado antes de ler o corpo inteiro quando passar do limite; grava o pedido pendente e enfileira o job na mesma transação; responde `202` com o identificador;
   - `GET /documents` e `GET /documents/{id}`: estado da ingestão do próprio usuário (pendente, processando, pronto, recusado, falhou), com o motivo categórico; outro dono e inexistente recebem o mesmo 404.
4. **Reconciliação**: pedido pendente sem job correspondente é detectado e reenfileirado (ADR-0012 item 3); reenvio do mesmo arquivo pelo mesmo dono reaproveita a versão (ING-REC-001), sem duplicar chunk nem ponto.
5. O chat passa a enxergar o documento assim que a ingestão termina (as versões do dono já são lidas pela T-025).
6. Testes antes do produto (G3), com Postgres e Qdrant descartáveis; modelos externos só como dublê dentro dos testes; uma prova real ponta a ponta (cadastro, envio, ingestão pelo worker, chat sobre o documento).

## Fora do escopo

- Avaliação online por amostragem (ADR-0012 item 2): é trilha LLM e vem numa mudança própria.
- Exclusão de documentos e de versões, cota por usuário, antivírus.
- `apps/web`, deploy, CI.

## Riscos

- **Conteúdo do usuário entrando no sistema**: arquivo malicioso para o parser (bomba de zip em DOCX, PDF malformado), injeção indireta (já tratada pela ingestão) e esgotamento de disco/memória. Mitigação: limite de tamanho antes da leitura, validação de formato pelo conteúdo e não só pela extensão, Docling só no worker, revisão `seguranca-llm` obrigatória.
- **Dependência nova**: `procrastinate` 3.12.0 (2026-11-19), que puxa `psycopg-pool`, `asgiref`, `attrs`, `croniter`, `python-dateutil`, `tzdata`. Resolve com o stack atual respeitando a carência de 7 dias (conferido em 2026-11-30).
- **Carga no Postgres**: fila, linhagem e API no mesmo banco (limite aceito na ADR-0012, com critério de revisão).
- **Custo das APIs**: cada documento gera um embedding por chunk e chamadas ao juiz de injeção nos chunks suspeitos.

## Esclarecido (humano, G1, 2026-11-30)

- Tamanho máximo do arquivo: **20 MiB**, configurável.
- Armazenamento até o processamento: **bytes no Postgres da aplicação**, apagados quando a ingestão termina.
- Limite por usuário: **10 envios por hora e 2 ingestões simultâneas**, configuráveis.
- Dependência `procrastinate` aprovada junto com a proposta.
- "Só documente": nesta etapa só delta, design e tarefas; nenhuma tarefa é despachada sem permissão específica (G2).
