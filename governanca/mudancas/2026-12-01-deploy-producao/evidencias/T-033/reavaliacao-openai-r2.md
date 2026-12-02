# Reavaliação OpenAI R2 — T-033

Data: 2026-12-02, consulta final de CI às 17:08 UTC. Executor google; revisor openai. Commit de implementação `89bea716e6042bd93c74af5b2a959dab56e7227a`; HEAD observado `780a7c067354ca9acdf1908090d128e14ddf1b84`. Dispatch `ctx_6a67327a4a5b`.

**Veredito: reprovada tecnicamente.** As correções fecham boa parte dos achados anteriores, mas introduzem duas regressões confirmadas no caminho Langfuse. Os dois CIs consultados falharam. Não há aceite final nem aprovação integral de segurança/produção neste parecer.

## Achados que impedem aprovação

### N1 — P1 — A pilha sem Langfuse também exige todos os seus segredos

**Falhou.** `infra/compose.prod.yaml:29-59` mantém as expressões obrigatórias `${LANGFUSE_...:?}` no arquivo base, tanto na extensão `x-langfuse-common-env` quanto nos serviços com perfil. Compose interpola o arquivo antes de filtrar serviços pelos perfis. Assim, a pilha básica falha se o operador deixa vazios os segredos da seção opcional de `.env.production.example`, mesmo sem passar `--profile langfuse` ou o overlay. Isso contraria ADR-0019 §4 e o pedido de R2 de preservar a operação sem Langfuse.

Sonda independente: ambiente sintético de `infra/tests/conftest.py::sample_prod_env`, removendo **todas** as variáveis `LANGFUSE_*` do ambiente herdado e sintético; `docker compose -f infra/compose.prod.yaml --env-file /dev/null config -q`, sem perfil. Resultado: exit 1, incluindo:

```text
error while interpolating services.clickhouse.environment.CLICKHOUSE_PASSWORD: required variable LANGFUSE_CLICKHOUSE_PASSWORD is missing a value: Defina LANGFUSE_CLICKHOUSE_PASSWORD
```

Os testes de base sempre preenchem também os segredos opcionais; o teste de ausência usa somente perfil ativo. Por isso ambos passam sem detectar a regressão. Mover as definições opcionais e suas interpolações obrigatórias para o arquivo opcional, ou fornecer outra separação real que dispense esses segredos na base, mantendo a recusa quando o recurso for habilitado. Acrescentar caso de configuração básica com todos os `LANGFUSE_*` ausentes.

### N2 — P1 — Redis não lê o arquivo 0600 criado como root

**Falhou.** O entrypoint de `redis` em `infra/compose.prod.yaml` cria `/tmp/redis.conf` com `umask 077`, como root, e chama `docker-entrypoint.sh redis-server /tmp/redis.conf`. O entrypoint oficial da imagem inspecionada troca para o usuário `redis` via `setpriv`; só ajusta ownership dentro do diretório de trabalho `/data`. O arquivo em `/tmp` continua root:root/0600 e não pode ser lido. O perfil não fica saudável; o overlay acrescenta dependência de `langfuse-web` nas apps.

Sonda independente na imagem exata já disponível, sem rede, sem volumes persistentes, com raiz somente leitura e o mesmo conjunto de capabilities; `/data` foi preparado em tmpfs com uid/gid do Redis para isolar a falha do arquivo:

```sh
docker run --rm --network none --read-only \
  --tmpfs /tmp:size=16m --tmpfs /data:uid=999,gid=1000 \
  --cap-drop ALL --cap-add SETGID --cap-add SETUID \
  --security-opt no-new-privileges:true --entrypoint /bin/sh \
  docker.io/redis:7.4.12-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe \
  -eu -c 'umask 077; printf "requirepass review-synthetic\nmaxmemory-policy noeviction\n" > /tmp/redis.conf; exec docker-entrypoint.sh redis-server /tmp/redis.conf'
```

Resultado: exit 1, `Fatal error, can't open config file '/tmp/redis.conf': Permission denied`. O valor usado é sintético, sem credencial real. Garantir ownership/acesso do usuário efetivo preservando 0600, preparar permissões dos volumes com as capabilities adequadas e provar a partida real do Redis endurecido. O teste atual de M2 só verifica ausência de `--requirepass` em `command`, sem iniciar Redis.

## Reavaliação de R1–R5

| Achado | Status | Conclusão e evidência |
| --- | --- | --- |
| R1 — retenção semanal | Passou | `backup.sh` substitui `date -d` por cálculo do dia da semana em awk. O caso `test_r1_retencao_semanal_preserva_4_domingos_no_alpine` extrai a função e o bloco do script real e prova, na imagem Alpine, sete diários, quatro domingos adicionais e exclusão dos excedentes. `pytest-r2.txt`: Passou. |
| R2 — segredos padrão | Passou | Os defaults conhecidos foram removidos e o teste recusa cada segredo ausente com perfil ativo. O defeito original está corrigido; N1 e N2 impedem aprovar o comportamento completo. |
| R3 — remoção de volumes | Passou | `restaurar-host.sh:67-70` derruba sem `-v`, remove nominalmente só os três volumes de dados e preserva os do Caddy/Langfuse. A focal aprova o caso estático e rejeição de tag inválida. Preservação real com execução completa do wrapper: Não executado nesta revisão; o caso não executa uma restauração válida pelo wrapper. |
| R4 — conexão das apps ao Langfuse | Passou | `compose.langfuse.yaml` acrescenta rede, dependência saudável, chaves, host interno, ambiente e release às apps; teste resolve e confere a composição. Partida completa/exportação de trace: Bloqueado por N2 nesta configuração. A declaração de rede não é prova de exportação real. |
| R5 — versões dos pacotes de backup | Passou | Dockerfile fixa `curl=8.23.0-r0`, `jq=1.8.2-r0`, `age=1.3.2-r1`; build e teste estático passam. Datas de APKINDEX estão registradas no Dockerfile/relatório do executor, sem captura bruta nesse conjunto. Conformidade temporal independente de todas as bases/pacotes: Bloqueado por falta de evidência completa; não afirmar reprodução integral dos passos apt/apk pelo digest da base. |

## Reavaliação dos achados de segurança

| Achado | Status | Conclusão |
| --- | --- | --- |
| M1 — cifra e integridade do backup | Passou | Dump enviado diretamente a `age`; snapshots transitórios em `/tmp`, cifra antes da gravação em `/backup`, modos 0700/0600. Restore usa `pipefail`, `set -f`, exige `.files` objeto não vazio e `.collections` array, procura o hash de cada artefato efetivamente restaurado e valida nomes. Negativos de manifesto/traversal passam; focal restaura Postgres e Qdrant cifrados. Isso cobre os defeitos de implementação apontados. Cópia cifrada off-VM continua Bloqueado por depender de destino/procedimento operacional e prova T-035; não foi implementada transferência automática. Hash/age não autenticam a identidade do autor do backup: alguém com a chave pública também pode produzir novos cifrados. |
| M2 — segredos e Redis | Falhou | Defaults removidos e senha fora da CLI do servidor, mas N1/N2 deixam operação básica/opcional defeituosa. |
| M3 — dockerignore recursivo | Passou | Regras `**/.env*`, `**/node_modules`, `**/.venv`, caches/bytecode; `.dockerignore` ineficazes das apps removidos. O COPY posterior ao npm ci não recebe node_modules do host pelo contexto raiz. |
| M4 — Node antigo | Passou | Builder e runtime passam a Node `22.23.5-bookworm-slim` pelo digest `be979e...debd6eb`; build local registrado passa. A versão antiga foi retirada. Não é declaração de ausência de todas as CVEs; publicação em 2026-11-24 é informação do executor, sem verificação remota independente nesta revisão. |
| M5 — logs | Passou | Todos os serviços recebem driver local 10m/5; API usa `--no-access-log`. Rotação por tamanho não equivale a prazo de retenção em dias; política operacional permanece no runbook. |
| B1 — OpenAPI na borda | Passou | Caddy responde 404 ao caminho removido `/openapi.json`, mantendo healthcheck interno; teste vivo usa `/api/probe` e verifica 404 no esquema. |
| B2 — corpo web e idle | Passou | `max_size 1MiB` na web e `idle 2m`. `write 0` continua global; risco residual de cliente lento não foi eliminado nem medido. |
| B3 — IP reservado | Passou | Pool dinâmico `172.30.10.128/25` exclui o endereço confiável fixo `.10`. |
| B4 — saída da web e proxy alternativo | Passou | `edge` interna, `public` só no Caddy e web sem `TRAINING_API_ORIGIN`; proxy Next cai no loopback, enquanto Caddy encaminha `/api/*` diretamente. |
| B5 — restrições dos serviços | Passou | Todos com cap_drop ALL/no-new-privileges; Postgres com capabilities selecionadas; Qdrant unprivileged/read-only; backup e Caddy read-only/tmpfs. Caddy continua root com capability limitada, portanto não declarar todos os serviços não root. Partida operacional de todo o perfil opcional não foi provada e falha em N2. |
| B6 — autenticação Qdrant | Passou | API key obrigatória em Qdrant/apps/backup; scripts enviam header; focal real recusa acesso sem chave e aceita com ela. Evidência adicional de passagem pelo cliente das apps em `relatorio-b6-apps.md`/T-039, com limites explícitos: a jornada relatada da T-039 usou servidor sem autenticação. Não equivale à jornada inteira autenticada. |
| B7 — papel backup e admin TCP | Passou | Initdb cria papel somente leitura com pg_read_all_data, usado no dump; restore troca para migrador. pg_hba rejeita admin por TCP; focal real prova a recusa. |
| B8 — volumes na restauração | Passou | Mesmo fechamento de R3, limitado à inspeção/caso estático do wrapper. |
| B9 — etiqueta do manifesto | Passou | Antes de derrubar a pilha, aceita apenas SHA hexadecimal completo ou tag local sob flag explícita; caso negativo passa. Formato não comprova origem/autenticidade ou aprovação do commit escolhido. |
| B10 — APK fixado | Passou | Mesmo fechamento de R5. |
| B11 — CSP unsafe-inline | Não executado | Adiado expressamente pelo coordenador para revisão OWASP e dono frontend; permanece pendente, sem ser reclassificado como corrigido ou aceito pelo revisor. |
| B12 — bancos padrão | Passou | CONNECT/TEMP revogados de PUBLIC em postgres/template1; focal prova acesso recusado ao papel de execução. |

## PyTorch CPU, casos e alcance das provas

**Passou** no recorte de dependências: comparação TOML do lock anterior a `89bea71` com o atual confirma 19 nomes CUDA/triton removidos, nenhum nome adicionado e mudança de build apenas em torch/torchvision para `2.15.0+cpu`/`0.29.2+cpu` na plataforma Linux. Há entradas próprias de macOS no índice CPU. Índice oficial explícito e sources restritos a esses dois pacotes; `exclude-newer = "7 days"` preservado. O wheel Linux x86_64 cp313 de torch registra upload em `2026-10-28T13:19:05Z`, com hash. A autorização de mudança de origem/lock está no corpo da tarefa.

`torch-cpu.md` registra API 14,4→6,95 GB e worker 12,1→4,58 GB; prova do reranker offline passa em `pytest-r2.txt`. São tamanhos e resultados registrados pelo executor, sem novo build ou medição pelo revisor. Redução da imagem não prova redução proporcional de RSS nem novo pico de ingestão. Limite do worker segue 5 GiB, acima do pico previamente medido de 2,66 GB, com init e prazos preservados; medição conjunta final é da T-035.

Conferidos `alteracao-casos-r2.txt` e `alteracao-casos-r2-f.txt`: novas variáveis, chave Qdrant nos probes, artefatos `.age`, chave efêmera nos testes e novos caminhos de rede correspondem aos achados autorizados. F1 passa a decifrar para temporário antes de ler PGDMP; F2 ignora comentários; F3 corrige quebra de linha. As asserções de segurança foram preservadas. O segundo artefato mostra o diff do backup e hashes do teste de hardening, mas não inclui seu diff F2/F3; o código atual e a focal confirmam o ajuste descrito.

A prova principal tem **52 passed, 3 failed, 1 deselected**, exit 1, em 780,26s; a focal tem **3 passed**, exit 0, em 26,52s. São 55 casos agregados, incluindo T-034 e verificações documentais T-035, não 55 casos exclusivos da T-033 nem uma suíte integral final verde. A jornada de produção foi desmarcada. Há 38 avisos de limpeza de diretórios temporários na focal; não omiti-los ao descrever a limpeza. Validador independente de retomada: **Passou**, 10 mudanças, 39 tarefas, 65 requisitos vivos; isso não reverte a falha histórica do validador em CI.

## CI consultado, sem rerun

Comandos: `gh run list --limit 8 --json ...`, `gh run view <id> --json status,conclusion,jobs,headSha,url` e leitura de logs dos jobs falhos. Nenhum disparo, rerun ou cancelamento.

| Commit / execução | Status | Resultado observado |
| --- | --- | --- |
| `89bea71` — [46902390968](https://github.com/CaiqueSBrito/training-system/actions/runs/46902390968) | Falhou | completed/failure. API, worker e backup buildaram; web falhou no build por contexto `apps/web` incompatível com COPYs relativos à raiz. Validador falhou porque duas propostas arquivadas não estavam concluídas/canceladas. Python: 18 falhas, 1398 sucessos, 10 skips, 212 erros (788,77s), incluindo setups sem GEMINI_API_KEY e configurações sem API_ATTEMPT_KEY_SECRET, além de falhas de spans ADK. Vitest: 1 falha/52 sucessos, `ModuleNotFoundError: training_observability` na conferência OpenAPI. Publicação GHCR skipped. |
| `780a7c0` — [46923872244](https://github.com/CaiqueSBrito/training-system/actions/runs/46923872244) | Falhou | completed/failure, updatedAt `2026-12-02T16:29:13Z`. Validador agora passou; builds API/worker/backup passaram. Build web e Vitest repetem os defeitos acima. Python: 18 falhas, 1398 sucessos, 10 skips, 212 erros (788,79s). Publicação GHCR skipped. |

Causas concretas visíveis no workflow atual: `.github/workflows/ci.yml` usa `context: apps/web` nas duas matrizes de imagem, enquanto o Dockerfile requer raiz; o job web sincroniza só `--package training-api`, insuficiente para o import de observability observado. Cabe à T-034 e aos donos dos testes corrigir esses resultados; não atribuir todos os erros Python a uma única causa nem inserir chaves reais de provedores no CI para mascará-los. **DEP-CI-001 Falhou**; builds locais da T-033 não substituem essa prova.

## Limites e encaminhamento

Único arquivo escrito: este relatório. Nenhum build ou suíte reexecutado; nenhum backup, restauração ou alteração de volume/serviço compartilhado. As sondas novas foram somente configuração de Compose e leitura/partida efêmera de imagem Redis já existente, com rede desabilitada e dados só em tmpfs. `docs/operacao/deploy.md` apareceu modificado por outro trabalho e foi preservado. Sem commit/push/gates.

Corrigir N1/N2 e acrescentar regressões que provem configuração sem Langfuse e partida real do Redis; retomar a revisão após as provas. A restauração completa pelo wrapper, acesso da chave privada montada pelo UID 70 e dimensionamento do tmpfs de backup (256 MiB, onde cada snapshot bruto é materializado integralmente) também precisam de prova operacional na T-035: o teste pequeno usa identidade por ambiente, não valida o caminho de arquivo do operador nem coleções maiores que o tmpfs. Cópia off-VM, jornada restaurada, RTO e trace real não ganham status Passou por esta revisão. B11 permanece no escopo OWASP explicitamente adiado.
