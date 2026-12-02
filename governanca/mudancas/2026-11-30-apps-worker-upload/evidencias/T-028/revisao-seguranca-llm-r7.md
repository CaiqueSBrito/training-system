Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit 15a7641, 2026-12-02.

# Revisão seguranca-llm — T-028 R7: limites do parse isolado

## Veredito: Passou, com ressalvas que não bloqueiam

Respostas diretas às três perguntas:

1. **Prazo como timeout transitório.** Não há amplificação de 8 vezes. O custo por envio cresce em torno de 3 vezes, e em casos extremos até umas 5 vezes. Mesmo assim, o total que um dono consegue ocupar continua dentro do envelope do N1. O que limita o atacante passa a ser o teto de 2 ingestões ativas, e não mais o de 10 envios por hora.
2. **CPU, memória e FSIZE como `erro_interno` definitivo.** A contenção se mantém. Não há nova tentativa, os bytes são apagados e cada envio custa no máximo um orçamento.
3. **Mensagem ao usuário.** Ele recebe só `estado` e `motivo`, ambos de uma lista fechada, sem nenhum detalhe interno.

Não editei arquivos, não rodei testes, não li `.env` e não fiz chamadas de rede.

---

## 1. Prazo excedido virou retry: há amplificação de DoS?

### Caminho que o atacante controla
O documento hostil mais eficaz para estourar o **prazo** (e não a CPU) é um Markdown ou DOCX grande, com muitos trechos. O parse é barato. Na indexação, cada trecho gera em sequência chamadas de rede: triagem, juiz e embedding. Também gera `_verify_batch` e escritas de renovação e ack (`protocol.py:195-235`).

Esse tempo é quase todo de espera, então o documento chega aos 600 s de relógio usando pouca CPU. Não existe teto de trechos por documento: procurei por `max_chunks` e similares em `packages/` e não achei nada.

Um documento preso à CPU não chega a esse caminho. Isso vale porque:
- o limite de CPU (300 s) é menor que o prazo (600 s), em `config.py:21,23`;
- o filho roda com uma thread nativa só (`isolation.py:60-61`);
- a CPU de todas as threads é somada em RLIMIT_CPU.

Assim, um documento que usa muita CPU estoura a CPU primeiro e termina de forma definitiva.

### Quantas execuções completas cabem nas 8 tentativas
O kill não libera a reserva, cuja lease dura 900 s (`protocol.py:24`). Uma nova tentativa só reaproveita a reserva depois que a lease vence (`repository.py:355-357`). Antes disso, ela devolve `IngestionBusy`, que vira `conflict` transitório (`jobs.py:90-91`).

O backoff é `min(30·2^n, 600)` (`jobs.py:40`). A linha do tempo fica assim [INFERÊNCIA: depende do instante da última renovação e da latência do scheduler]:

| Tentativa | Início aproximado (s) | Resultado |
|---|---|---|
| 0 | 0 | execução completa, `WallTimeExceeded` em 600 |
| 1 | 630 | Busy (a lease vale até cerca de 1500) |
| 2 | 690 | Busy |
| 3 | 810 | Busy |
| 4 | 1050 | Busy (só roda se a última renovação tiver ocorrido antes de 150 s) |
| 5 | 1530 | execução completa |
| 6 | 2730 | Busy em regra |
| 7 | 3330 | execução completa; termina em `falhou/indisponibilidade_temporaria` (`jobs.py:168,173-174`) |

No caso típico são **3 execuções completas**, cerca de 1800 s de worker por envio, espalhadas por uns 65 min. Há ainda uns 5 spawns curtos que só encontram Busy.

O pior caso é de umas 5 execuções completas. Ele exige que o filho fique travado sem renovar a lease por mais de cerca de 450 s, o que é pouco provável porque há renovação a cada etapa de cada trecho.

O cenário de 8 × 600 s não acontece, porque a lease (900 s) é sempre maior que o prazo (600 s) e as primeiras esperas do backoff.

### Comparação com o N1
- **Pedidos ativos.** O pedido continua `processando` durante todo o backoff (`touch` só atualiza `updated_at`). Por isso ele conta no limite de ativos (`documentos.py:70-72`). Cada dono mantém no máximo 2 pedidos nesse ciclo de cerca de 65 min, o que dá uns 3300 s de demanda de worker por hora.
- **O N1 já cobria esse volume.** Ele aceitou cerca de 83% de um worker por usuário, com jobs de 300 s, e "duas contas saturam". Com documentos presos ao prazo (600 s), o cenário anterior já permitia 10 × 600 s = 6000 s por hora, acima da capacidade de 3600 s.
- **O teto por dono não muda de ordem.** Ele vem de "2 ativas × tempo de relógio × concurrency=1". A R7 só troca o controle que limita (de 10 por hora para 2 ativas).
- **Não há bloqueio entre donos.** A reserva é por dono e hash, então não existe Busy cruzado.
- **Reenfileiramento.** A reconciliação não reabre pedidos: ela só pega pedidos sem job em `todo`/`doing`, e o retry fica em `todo`.

### Ressalva R7-1 (Baixa, residual do N1): embeddings repetidos a cada nova execução
- **Onde:**
  - `protocol.py:199-201`: decisões do juiz já persistidas são reaproveitadas, então o juiz não é chamado de novo.
  - `protocol.py:211`: `embed_document` roda de novo para todo trecho permitido, mesmo com ack de índice já gravado (`:227`).
  - `protocol.py:165`: ao retomar, o job de reconciliação começa com `cursor=None`.
- **Efeito:** um documento cujo embedding sequencial dos primeiros K trechos já passa de 600 s nunca avança. Em cada execução completa ele paga de novo os embeddings até K, ou seja, cerca de 3× (até 5×) por envio, contra 1× antes.
  - O custo por hora por dono continua limitado pelo tempo de worker, como no N1.
  - Documentos legítimos grandes sofrem o mesmo travamento. Isso é funcional e já está registrado como "não comprova suporte ao máximo".
- **Correção (fora do escopo do worker, dono `packages/ingestion`):** ao retomar, pular embedding e upsert de trechos que já têm `index_ack` com o mesmo `decision_revision` e `input_sha256`. Outra opção é impor um teto de trechos por documento calibrado contra `WORKER_WALL_SECONDS`.
  - Se a coordenação não quiser nenhuma repetição, existe a variante prevista na proposta: prazo vencido vira `falhou/erro_interno` definitivo.
  - A equidade por dono, que é a correção do N1, cobre as duas situações.

## 2. CPU, memória e FSIZE como `erro_interno` definitivo ainda contêm documentos hostis?

Sim. Os pontos verificados:

- **Classificação.** `ResourceRejected` vira `_failure('internal')`, com `retryable=False` (`jobs.py:79-80`). A ordem está certa: `WallTimeExceeded` é avaliado antes, em `jobs.py:77-78`.
  - Sem retry, `finish` grava `falhou/erro_interno` e apaga os bytes (`jobs.py:173-178`, `documentos.py:111-124`).
  - O custo por envio fica limitado a um orçamento (300 s de CPU, 600 s de relógio).
- **Memória.** `MemoryError` em qualquer ponto da cadeia `__context__` vira `resource` (`isolation.py:42-49,74-75`). Isso vale também depois de `raise … from None` no protocolo, porque `__context__` continua preenchido.
  - Um aborto nativo (pdfium, lxml) aparece como `exitcode≠0` e vira `ResourceRejected` (`isolation.py:128-129`).
  - O resultado é sempre definitivo e nunca volta como retry.
- **Fronteira.** O `except ResourceRejected: raise` (`isolation.py:133-134`) preserva a subclasse `WallTimeExceeded`. Falhas de start, join ou IPC viram `ResourceRejected` genérico (`:135-137`). O timeout só é emitido depois de `is_alive()`, `kill()` e `join()` (`:122-125`), então não há como forjá-lo pelo payload.
- **Um filho comprometido pode pedir retry** (enviando `{'stage':'timeout','retryable':true}`). Isso já era possível antes da R7 e é dominado pelo I1, já aceito: o filho tem as credenciais. Não é risco novo.

### Ressalva R7-2 (Baixa, endurecimento): falta validar CPU < prazo
- **Onde:** `config.py:31-35`.
- **Problema:** a contenção acima depende de `cpu_seconds < wall_seconds`, o que é verdade no padrão (300 < 600) mas não é validado. Se alguém configurar `WORKER_CPU_SECONDS ≥ WORKER_WALL_SECONDS`, um documento preso à CPU e de thread única passa a vencer o prazo antes. Com isso ganha até 8 tentativas, e a premissa da R7 de "CPU definitiva, prazo transitório" deixa de valer.
- **Correção:** em `__post_init__`, recusar `cpu_seconds >= wall_seconds`. Vale também recusar `wall_seconds >= 900`, a lease de `protocol.LEASE_SECONDS`, para manter a relação documentada no README.

### Informativo R7-3: o handler de SIGXCPU nunca dispara
- **Onde:** `isolation.py:64,67`.
- **Detalhe:** com o limite soft igual ao hard, o Linux manda SIGKILL ao chegar no limite e não manda SIGXCPU antes (`posix-cpu-timers`, a checagem do hard vem primeiro) [INFERÊNCIA: comportamento do kernel, não executado].
- **Efeito:** o estouro de CPU chega como `exitcode -9` e vira `ResourceRejected`, que dá `internal`. A classificação final é a mesma, então não há impacto de segurança. Só o handler de SIGXCPU fica sem uso.
- **Correção:** nenhuma é obrigatória.

## 3. O usuário recebe detalhes internos?

Não.

- **Superfície pública.** É só `DocumentoPedido`, com `estado` e `motivo` vindos de uma enumeração fechada (`contracts/documentos.py:76-91,147-160`, `lineage/documentos.py:49-53`).
  - Durante os retries o usuário vê apenas `processando`.
  - No fim vê `indisponibilidade_temporaria` (prazo) ou `erro_interno` (recurso, morte ou IPC), sem fase, sinal, causa ou fornecedor.
- **Logs.** Registram só a categoria e o nome do tipo (`jobs.py:165`).
- **Fila.** `IngestaoTransitoria` tem mensagem fixa e é levantada fora do `except`, com `from None` (`jobs.py:31-34,167-172`). A Procrastinate não recebe a cadeia de exceções.
- **IPC.** Usa só códigos de lista fechada, sem `str(exc)` (`isolation.py:74-91`).
- **Documentação.** README (`:67-79`) e `classificacao-erros.md:58,99` batem com o código.

## Resumo

| Item | Status | Evidência |
|---|---|---|
| Amplificação pelo retry do prazo | Passou com ressalva R7-1 | Cerca de 3× (até 5×) por envio, não 8×; teto por dono limitado por 2 ativas, dentro do N1 |
| Contenção de CPU, memória e FSIZE | Passou com ressalva R7-2 | `jobs.py:79-80`, `isolation.py:42-49,74-75,128-129`; falta validar CPU < prazo em `config.py:31-35` |
| Mensagem ao usuário sem detalhes internos | Passou | Contrato fechado, logs só com categoria e tipo, `from None` |
| Testes, lint, payloads | Não executado | Proibido no despacho |

**Recomendação para registro:** reabrir a nota do N1 com os números atualizados (o limite que vale agora é 2 ativas, com cerca de 1800 s de worker por envio hostil). A R7-1 e a R7-2 ficam como ressalvas que não bloqueiam. A R7-2 é uma alteração pequena no worker. A R7-1 cabe ao dono de `packages/ingestion` ou entra junto com a correção de equidade do N1.

**Arquivos revisados:**
- `apps/worker/src/training_worker/{isolation,jobs,config,reconciliation}.py` e `apps/worker/README.md`
- `packages/ingestion/src/training_ingestion/protocol.py` (linhas 1-333)
- `packages/lineage/src/training_lineage/documentos.py` e `repository.py` (reserve e lease)
- `packages/contracts/src/training_contracts/documentos.py` (motivos e `DocumentoPedido`)
- Em T-028: `proposta-r4-3.md`, `relatorio-r7.md`, `revisao-seguranca-llm-r4.md` (N1, I1, I2) e `classificacao-erros.md`