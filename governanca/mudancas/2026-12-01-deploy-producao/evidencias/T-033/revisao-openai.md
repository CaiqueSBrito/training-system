# Revisão OpenAI — T-033

Data: 2026-12-02. Commit: `c1442d7df8561b052cb2c821f5fcd149d1a4722f`. Autor executor: google; revisor: openai. Dispatch de revisão: `ctx_23fc58de3872`.

**Veredito: reprovada tecnicamente; corrigir R1–R5 antes de concluir a T-033.** Os 32 casos existentes têm evidência agregada de sucesso, mas não cobrem os defeitos abaixo. Este parecer não altera a tarefa, os casos ou gates.

## Achados

### R1 — P1 — Retenção semanal apaga os backups que deveria preservar

**Falhou.** `infra/backup/backup.sh:112-118` passa `AAAAMMDD` a `date -d`. A imagem Alpine usa um `date` que não aceita esse formato; o fallback transforma a falha em `DOW=0`, e nenhum domingo é preservado além da janela diária. Com os padrões, os quatro semanais prometidos pelo design §9 são apagados após saírem dos sete backups diários.

Sonda independente, sem rede, volumes ou escrita, na imagem já existente:

```sh
docker run --rm --network none --read-only --entrypoint sh \
  ghcr.io/caiquesbrito/training-system/backup:t033-local-test \
  -c 'date -u -d 20261129 +%u'
```

Resultado: exit 1, `date: invalid date '20261129'`. A data corresponde a um domingo. Corrigir o formato para um aceito pelo utilitário efetivo e acrescentar caso de retenção que ultrapasse a janela diária, incluindo domingos. Nenhum backup real foi removido nesta revisão.

### R2 — P1 — Perfil de produção aceita segredos conhecidos quando faltam variáveis

**Falhou.** `infra/compose.prod.yaml:24-26,32,38,45,52` e serviços opcionais usam `changeme` e chave de cifragem toda zero como fallback de senha, salt e chave; `LANGFUSE_NEXTAUTH_SECRET` também tem fallback conhecido. As variáveis vazias do modelo acionam esses valores ao habilitar o perfil. Isso contraria DEP-SEG-001: segredo obrigatório ausente deve impedir a subida nomeando a variável, sem valor secreto no log. Ser um perfil opcional não torna esses defaults adequados à produção.

Exigir os segredos quando o perfil for habilitado por uma configuração/validação própria que preserve a operação sem Langfuse. Acrescentar prova com perfil ativo e segredo ausente; os 11 casos atuais verificam principalmente os segredos da pilha básica.

### R3 — P1 — Restauração remove volumes fora do conjunto autorizado

**Falhou.** `infra/backup/restaurar-host.sh:25-33` avisa sobre remoção dos dados Postgres/Qdrant e executa `compose down -v --remove-orphans`. Esse comando remove também `caddy_data` e `caddy_config` declarados no compose; o primeiro guarda certificados e a CA local. Ao restaurar na mesma pilha, perde-se a CA confiada na prova local; certificados ACME também precisam ser reemitidos. A operação excede os três volumes de dados enumerados no design §9 e a confirmação apresentada ao operador. O backup não inclui esse estado.

Derrubar os serviços sem remoção global de volumes e excluir explicitamente apenas os volumes de dados autorizados, respeitando o nome do projeto. Acrescentar prova de preservação do estado do Caddy. A remoção não foi executada pelo revisor.

### R4 — P2 — Habilitar Langfuse não conecta as apps ao serviço

**Falhou.** Em `infra/compose.prod.yaml`, API e worker só entram em `edge/backend/egress` e `backend/egress`, respectivamente; nenhum recebe `LANGFUSE_HOST`, chaves, ambiente ou release. Os serviços Langfuse só estão em `observability`, rede isolada. Portanto `--profile langfuse` inicia a infraestrutura sem habilitar a exportação das apps descrita no design §3/§4 e ADR-0019 §4, mesmo com as variáveis do modelo preenchidas.

Fornecer configuração opcional explícita que conecte as apps à rede e injete somente suas variáveis de observabilidade quando habilitada. Provar configuração resolvida e conectividade, sem alegar trace exportado sem uma leitura real do Langfuse. O acesso por túnel SSH descrito na ADR também precisa de procedimento concreto, pois não há porta do Langfuse publicada no host.

### R5 — P2 — Dependências da imagem de backup não estão fixadas como no design

**Falhou.** `infra/backup/Dockerfile:5` usa `apk add --no-cache curl jq`, enquanto design §2 exige versões fixadas de ambos. O digest da base não congela os índices/pacotes obtidos nesse passo. Falta também comprovação da carência de sete dias para essas versões e das datas de publicação de todas as bases; a ressalva de carência da revisão standalone não foi encerrada pelas provas de build.

Fixar versões/repositório apropriado e registrar a origem/data das dependências conforme ADR-0007. As instalações apt dos Dockerfiles Python/web também não são congeladas por snapshot; não afirmar reprodução integral apenas pelos digests e locks.

## Conferência dos requisitos e limites das evidências

| Item | Status | Conferência |
| --- | --- | --- |
| DEP-IMG-001 — apps não root, empacotamento e reranker | Passou | Dockerfiles finais usam `10001:10001` / `node`, estágios separados, venv não editável, sem cópia do checkout no runtime; raiz `.dockerignore` exclui segredos, testes e governança. Reranker fixado em `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`, flags offline e calibração incluída; 8/8 casos em `pytest-final.txt`, inclusive carga sem rede. Sem novo build nesta revisão. Auditoria existente de arquivos usa profundidade 4, não demonstra ausência de todos os testes de dependências transitivas nem inventário integral das camadas. Carência de todas as bases permanece Bloqueado por evidência ausente; R5 trata a divergência concreta. |
| DEP-TOP-001 — ordem e healthchecks | Passou | `migrate` depende de Postgres saudável; API/worker dependem de sucesso do migrate e Qdrant saudável; web depende de API e Caddy de web/API. Serviço de migração sem restart, healthchecks nos contínuos. 7/7 casos existentes, incluindo migração defeituosa impedindo as apps. |
| DEP-PRX-001 — proxy e SSE | Passou | Só Caddy publica 80/443 TCP; IP confiável específico no Uvicorn. `handle_path /api/*`, TLS, HSTS, `flush_interval -1`, compressão apenas na web; escrita global sem limite e transporte 300s para turno padrão 180s. Os 2 casos existentes passam com Caddy real e upstreams de teste: prova do proxy, não jornada real do chat. `response_header_timeout 60s` precede o SSE; a prova não mede espera longa pelos cabeçalhos. Aumentar o prazo configurável do turno exige ajustar proxy e encerramento juntos, conforme ADR. |
| DEP-BD-001 — isolamento e grants | Passou | Matriz corresponde à ADR-0020 R2; revogações de PUBLIC, EXECUTE explícito, UPDATE para bloqueio nas duas tabelas imutáveis e upsert de continuação. Initdb cria papéis separados, atributos restritos e limites 5/60; migrate aplica grants transacionalmente com identificador citado, compara head e verifica privilégios. Correção C1 usa OIDs. Focal final tem 2/2, com negativas 42501 e imutabilidade 23514. Este sucesso cobre as sondas; jornada completa de todas as operações legítimas com papel restrito ainda depende da T-035. |
| DEP-SEG-001 — pilha básica | Passou | Modelo sem chaves reais; segredos obrigatórios por variável, ambiente explícito por serviço; web/Caddy sem chaves das apps. Cookie Secure fixado verdadeiro; CSRF obrigatório e validado em código por comprimento/distinção. 11/11 casos existentes. |
| DEP-SEG-001 — perfil Langfuse | Falhou | R2. Não é possível aprovar o requisito integralmente enquanto esse caminho aceita segredos padrão. |
| DEP-BKP-001 — dados, modos e restauração focal | Passou | `umask 077`, diretórios gerados 0700, dump/snapshots/manifesto 0600, usuário 70:70, sem docker.sock. Qdrant antes de dump, manifesto SHA-256, verificação antes de upload/pg_restore, versão Qdrant compatível, restore sem owner/ACL e grants reaplicados. 2/2 casos existentes restauram SQL e ponto Qdrant numa pilha nova. Diretório raiz no host exige preparação 70:70/0700 pelo operador. |
| DEP-BKP-001 — operação completa | Falhou | R1 e R3; testes não exercitam retenção semanal nem wrapper de restauração do host. Login real após restore, jornada, comparação index_ack/pontos e RTO são Bloqueado nesta revisão, pois dependem da prova T-035 ainda ausente deste conjunto. O seed do teste não substitui esse ensaio. |
| Memória, init e sinais | Passou | Limites conforme ADR: API 4g, worker 5g, web 512m, migrate 512m, PG/Qdrant 2g e Caddy 256m. Worker 5 GiB acomoda o pico residente registrado de 2,66 GB e o limite de dados do subprocesso de 4 GiB; memória virtual de 14,1 GB não equivale a RSS. `init: true` nas três apps, comandos exec, stop grace API 240s/worker 600s e Uvicorn 230s. Isso confere a configuração, sem medir novamente picos ou provar drenagem de carga máxima; medição conjunta e margem final ficam para T-035. |

## Casos aprovados e histórico

Conferidos os ajustes autorizados no corpo da tarefa e os artefatos de alteração B2/B3, C2, L159 e `-q`: B2 mantém dependências saudáveis e executa migrate separado; B3 transfere a auditoria para UID 70 com montagem somente leitura, acrescentando modos; C2 só amplia segredo sintético; L159 exige os seis atributos falsos na representação textual correta; `-q` remove command tags, preservando erros e SQLSTATE. Não há redução das asserções de privilégios/integridade nesses ajustes. O teste de migração falha continua presente.

`pytest.txt` preserva 39 sucessos/4 falhas; `pytest-focal-c1c2.txt` preserva 3/1; `pytest-final.txt` preserva 43/2, sendo uma falha T-033 e outra T-035; `pytest-focal-bd.txt` fecha a falha T-033 com 2/2. Portanto 32/32 da T-033 é uma agregação de execuções, não uma suíte integral final verde. Avisos de limpeza de diretórios de backup continuam no focal final. Os hashes aprovados atuais foram aceitos pelo validador de retomada: **Passou**, `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva`.

## CI deste push — sem rerun

Consultados `gh run list --commit c1442d7df8561b052cb2c821f5fcd149d1a4722f --json ...` e `gh run view 46890455897 --json status,conclusion,jobs,url,headSha,updatedAt`.

Execução [CI 46890455897](https://github.com/CaiqueSBrito/training-system/actions/runs/46890455897), evento `push`, criada `2026-12-02T13:20:38Z`, SHA exatamente igual ao revisado. Observação durante esta revisão: `status=pending`, `conclusion=""`, `jobs=[]`, `updatedAt=2026-12-02T13:20:39Z`. **Bloqueado** para concluir sucesso/falha do CI: execução ainda sem resultado; nenhum rerun, cancelamento ou disparo efetuado. O coordenador deve consultar o desfecho da mesma execução.

## Escopo efetivamente executado

Leitura de AGENTS, pipeline, progresso, delta/design, T-033, ADRs 0019/0020, código, casos e evidências; git log/status/show; validador obrigatório; consultas somente leitura ao GitHub e inspeção de imagem existente; uma sonda efêmera de `date`, executada duas vezes para confirmar separadamente o código de saída. Nenhum build, suíte, migração, backup/restauração real, commit, push, deploy ou modificação de serviço compartilhado. Único arquivo escrito: este relatório. `docs/operacao/deploy.md` já estava modificado por outro trabalho e foi preservado. Encaminhar os achados aos donos e criar os casos de regressão na etapa de correção autorizada.
