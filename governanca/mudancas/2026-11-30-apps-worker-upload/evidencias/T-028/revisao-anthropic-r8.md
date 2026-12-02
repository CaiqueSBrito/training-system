# Revisão anthropic da T-028 R8: ordem CPU < prazo < lease

Revisor: anthropic (worker Orca `task_2d8400f73a96`, dispatch `ctx_a03be1291cd2`). Data: 2026-12-02.
Objeto: a R8 do rag-backend (openai), descrita em `relatorio-r8.md`, que responde à ressalva R7-2 de `revisao-seguranca-llm-r7.md`. A R8 **não está commitada**: está na árvore de trabalho sobre `1477423`, que é a base citada no despacho e só registra a revisão de segurança da R7. Os arquivos revisados foram `apps/worker/src/training_worker/config.py` (diff contra o HEAD), o novo `apps/worker/tests/test_worker_r8_config_limites.py` (sha256 `93f450a0…bd45`, igual ao do relatório) e o diff de parâmetros em `test_worker_r7_semantica_limites.py` e `test_worker_security_r4.py`.
Somente leitura. A única alteração é este arquivo.

## Veredito

**Aprovado com ressalvas.** Nenhum achado bloqueia. A validação corrige a R7-2 como foi pedida. Os parâmetros dos testes R4 e R7 mudaram sem trocar o ramo que cada caso exercita, e nenhuma asserção foi alterada.

## Conferência

| Critério | Evidência | Status |
| --- | --- | --- |
| `cpu_seconds < wall_seconds` | `config.py:34-35` recusa a igualdade e a inversão com `ValueError`, e a mensagem cita só nomes de variáveis, sem valores sensíveis. | Passou |
| `wall_seconds < LEASE_SECONDS` | `config.py:10,36-37` reutiliza `training_ingestion.protocol.LEASE_SECONDS` (900, `protocol.py:24`), a mesma constante usada para reservar (`protocol.py:70,89`). Não há cópia do valor, então a regra acompanha a lease se ela mudar. | Passou |
| A validação não pode ser contornada | A regra fica em `__post_init__`, então vale para o construtor e para `from_env` (`config.py:62-72`, que constrói pela própria classe). Os casos R8 cobrem o construtor, o ambiente, o `.env` e a precedência do ambiente. A ordem das checagens é: positivos primeiro, depois CPU < prazo, depois prazo < lease. Um valor não inteiro nunca chega à comparação. | Passou |
| Padrões e configuração de produção | Os padrões 300 < 600 < 900 não mudaram (`config.py:23,25`). `.env.example:110,112`, `.env.production.example:56,58`, `infra/compose.prod.yaml:260,262` e `infra/tests/conftest.py:90,92` usam 300/600 e continuam válidos. Nenhuma outra chamada a `WorkerSettings(...)` no repositório fica inválida (busca por `WorkerSettings(`, `cpu_seconds=` e `wall_seconds=`). | Passou |
| R7, `test_R7_real_child_distinguishes_budget_from_content` | `wall`: CPU 4 < prazo 5, com `sleep(60)`. O sono não gasta CPU, então quem mata é o prazo, e a asserção exata `('timeout', True, …)` garante isso. `cpu`: CPU 1 < prazo 30, com laço ocupado. `memory`/`file`/`death`/`empty`/`ipc`/`parse`: CPU 29 < prazo 30, com tetos de memória e FSIZE intactos. As asserções não mudaram. | Passou |
| R7, `budget_app` (ramos pelo job) | `wall`: CPU 11 < prazo 12. A tentativa 0 confere `categoria == 'timeout'` e a marca pós-parse, e as tentativas 1–6 exigem `IngestaoTransitoria`. Se a CPU vencesse primeiro, o caso falharia de forma visível. `cpu`: 1/60. `memory`/`file`/`death`: 59/60. O ramo `internal` continua conferido pelo estado `falhou/erro_interno` e por `categoria=internal` no log. | Passou |
| R4, `test_R4_resource_limits_remain_enforced` | `wall`: 4/5. `cpu`: 1/10. `memory`/`file`: 9/10. O corpo e o `pytest.raises(ResourceRejected)` não mudaram. Ver a ressalva R8-1. | Passou, com ressalva |
| Casos congelados | `casos-intactos-r8.txt` traz os quatro sha256 iguais aos de `casos-intactos-r7.txt`. `test_worker_config.py` (congelado) usa os padrões e não precisou de ajuste. | Passou |
| Honestidade da prova | `pytest-r8.txt` guarda a falha original (5 failed, 57 passed): a fixture nova não tinha `APP_POSTGRES_*`, e o erro veio de `training_lineage/config.py:33`, antes da regra testada. Depois da correção, restrita à fixture, `pytest-r8-env-r2.txt` dá 5 passed. O relatório marca a suíte completa depois do ajuste como "Não executado", o que está correto. | Passou |

## Execução desta revisão

Uma execução da focal pedida, sem chamadas a modelos:

```sh
GEMINI_API_KEY='' OPENROUTER_API_KEY='' HF_HUB_OFFLINE=1 uv run pytest apps/worker/tests/test_worker_config.py apps/worker/tests/test_worker_r8_config_limites.py apps/worker/tests/test_worker_security_r4.py apps/worker/tests/test_worker_r7_semantica_limites.py -q -p no:cacheprovider
```

Resultado: **Passou**, com `62 passed, 6 warnings in 71.68s` e exit 0. É o mesmo conjunto da focal inicial da R8, agora todo verde no estado final da árvore, o que fecha a lacuna "suíte completa após ajuste: Não executado" para esses quatro arquivos.

## Ressalvas (não bloqueantes)

- **R8-1. Folga de CPU apertada nos casos de prazo.** Nos casos `wall` de baixo nível, a CPU caiu de 30 para 4 s. O filho spawn importa o módulo de teste, `training_worker.config` e agora também `training_ingestion` (novo import em `config.py:10`). Só esse import gastou cerca de 1,6 s de CPU no processo pai desta máquina, medido uma vez com `time.process_time()`. Numa máquina de CI mais lenta, a CPU pode vencer antes dos 5 s de prazo. No R7 isso aparece como falha, porque a asserção exige `timeout`. No R4, o caso `wall` só exige a superclasse `ResourceRejected`, e um kill por CPU passaria **silenciosamente** pelo ramo errado. Sugestão: usar margens maiores no par (por exemplo, CPU 20 e prazo 25, com `sleep(60)`), ou fazer o caso `wall` do R4 exigir `WallTimeExceeded`.
- **R8-2. Novo acoplamento de import.** Agora `config.py` importa `training_ingestion.protocol`, o que carrega o pacote `training_ingestion` (`__init__` importa `core` e `indexing`) em quem só lê configuração. É aceitável, porque o worker já depende da ingestão, e o ganho de reutilizar a constante é real. Fica a nota sobre o custo de import, ligada à R8-1.
- **R8-3. A documentação não registra a regra.** O README do worker (`apps/worker/README.md:58,60`), `.env.example` e `docs/operacao/deploy.md:83` não dizem que deve valer `WORKER_CPU_SECONDS < WORKER_WALL_SECONDS < 900`. Quem ajustar os limites na produção só descobre a regra quando o worker se recusa a iniciar. Uma linha no README e no `.env.example` resolve. O `deploy.md` pertence a outra tarefa (T-033).
- **R8-4. Prazo grande demais não é barrado.** A regra garante prazo < lease, mas um prazo perto de 899 s deixa pouca margem para o pai renovar ou terminar antes de a lease vencer. Isso não é bug, porque o padrão é 600, mas o limite útil é menor que o validado. Só um registro.

## Status

| Verificação | Status | Motivo |
| --- | --- | --- |
| Revisão estática de `config.py` e dos testes R8, R4 e R7 | Passou | Tabela acima |
| Pytest focal da revisão (config, R8, R4, R7) | Passou | 62 passed, exit 0 |
| Demais testes do worker (`test_worker_r5.py`, `test_worker_documentos.py`, `test_worker_classificacao.py`) | Não executado | O despacho limitou a execução a config e R4/R7 |
| Chamadas a modelos | Não executado | Fora do escopo; credenciais vazias |
| Commit da R8 | Não se aplica | Ainda não commitada; commit só com o humano |
| Gates ou aceite | Não se aplica | O revisor não aprova gate |
