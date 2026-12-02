# Revisão independente OpenAI — T-035

Data: 2026-12-02. Autor da implementação: google. Revisor: openai.
Snapshot da T-035: `129fd6b`; HEAD ao concluir a inspeção: `f283b9006d3be90f11c975169cfb1752bbaf210a` (diferença restrita à revisão e tarefa T-033, sem alteração dos artefatos aqui revisados).

**Veredito: Falhou — corrigir os dois achados abaixo antes de aprovar o runbook.** A jornada R4 registrada passou; os achados não alteram esse resultado histórico, mas impedem considerar o procedimento operacional integralmente verificado.

## Achados

### R1 — Alta: a chave privada 0600 pode ficar ilegível ao contêiner depois da exclusão dos volumes

- Referências: `docs/operacao/deploy.md:224` (seção 7.1), `docs/operacao/deploy.md:271`–287; `infra/backup/Dockerfile:15`; `infra/backup/restaurar-host.sh:65`–95.
- O runbook manda guardar a identidade com modo 0600 fora da VM e trazê-la temporariamente para `/tmp/backup-age.key`. Não manda instalar essa cópia com proprietário compatível com o **UID 70:70** que executa `age` no contêiner. Uma cópia 0600 pertencente ao operador ou a root não pode ser lida pelo UID 70; o bind mount `:ro` preserva proprietário e permissões.
- O wrapper confere apenas a existência do arquivo antes de derrubar a pilha e remover os três volumes de dados. A falha de leitura da identidade ocorre depois, durante a decifragem. Portanto, seguir o procedimento com uma cópia privada convencional pode deixar a aplicação indisponível, com os volumes antigos já removidos e sem conseguir restaurar.
- A jornada R4 não exercitou esse caminho: `infra/tests/test_dep_jornada_prod.py:721` passa `BACKUP_AGE_IDENTITY` por ambiente; `restaurar.sh` cria sua própria cópia 0600 já como UID 70. Também não chama `restaurar-host.sh`.
- Correção pedida: documentar a instalação temporária da identidade com dono/permissões compatíveis, sem torná-la pública, e a verificação de leitura/decifragem pelo mesmo usuário do contêiner **antes** da operação destrutiva. Manter custódia permanente fora da VM e remoção da cópia temporária; encaminhar eventual correção do wrapper ao dono da T-033. Uma prova focal do caminho de arquivo é necessária, sem repetir toda a jornada.

### R2 — Média: o comando de rotação do Postgres depende de variável ausente no shell do host

- Referência: `docs/operacao/deploy.md:319`–323; contrato em `infra/compose.prod.yaml:48`.
- O procedimento prepara as variáveis apenas em `/etc/training-system/.env.production`. `--env-file` fornece valores à interpolação do Compose; não define `APP_POSTGRES_ADMIN_USER` no shell que expande `psql -U "$APP_POSTGRES_ADMIN_USER"`. Numa sessão nova seguindo o runbook, o argumento será vazio (ou a expansão abortará sob `set -u`). No contêiner, a variável do administrador chama-se `POSTGRES_USER`.
- Isso impede executar a rotação conforme escrita. O exemplo também fixa `training_app`, embora `APP_POSTGRES_APP_USER` seja configurável, e coloca a senha nova em texto literal no comando, facilitando sua persistência no histórico/argv quando o operador substituir o marcador.
- Correção pedida: usar a identidade configurada dentro do contêiner, com expansão no contexto correto, e orientar entrada interativa de senha (por exemplo, o mecanismo `\password` do psql), sem senha literal no comando. Documentar a seleção do papel efetivo e manter a atualização do arquivo e a recriação dos consumidores.

## Conferência dos requisitos e das evidências

| Requisito | Status da revisão | Fundamentação |
| --- | --- | --- |
| DEP-RUN-001 | Falhou | Runbook cobre provisionamento, configuração, LGPD/ANPD como ação obrigatória do controlador humano, subida, atualização, rollback, backup e rotação; porém R1/R2 impedem executar com segurança dois procedimentos descritos. |
| DEP-PRX-001 | Passou | Jornada R4 aprovada, CA interna validada pelo cliente, HTTP redirecionado, web/HSTS e API pelo Caddy; SSE incremental real sem compressão. `Caddyfile` usa `flush_interval -1`, timeouts de transporte de 300 s para turno de 180 s e ausência de compressão na rota da API. |
| DEP-BKP-001 | Passou | No cenário local registrado: backup cifrado e auditoria, restauração em projeto novo com volumes vazios, login da conta existente, documento `pronto` com a mesma versão e linhagem de turno/item consultáveis. A aprovação do cenário não estende a prova ao wrapper de host com chave montada; essa lacuna é R1. |

- `jornada-pytest.txt`: **Passou**, um teste, dois desmarcados, 140,81 s; `pytest-runbook.txt`: **Passou**, dois testes estáticos. Inspecionado o corpo do teste, que exige conta real, ingestão real, fontes com `document_version_id`, linhagem de turno/item, backup `.age`, modos 0700/0600, hashes no manifesto, decifragem e consultas autenticadas após a restauração.
- `sse-timings.json`: E1 em 0,0331 s, E2 em 13,3865 s, E4 em 22,4499 s, E5 em 31,8356 s, E6 em 38,6726 s e final `ok` em 67,8517 s; intervalo registrado de **67,8185 s** entre primeiro progresso e final. Sustenta entrega incremental pelo proxy; a evidência não é apenas a ordem dos eventos num corpo já concluído.
- Os comandos e caminhos principais existem na T-033: Compose, migração/grants/initdb, Caddy, quatro scripts de backup/restauração e unidades systemd. Timer confere: 03:30 UTC, atraso aleatório de 15 minutos, persistente. Scripts implementam cifra `age`, hashes, validação de versão, coleção com `@`, restauração transacional e preservação de volumes Caddy/Langfuse no wrapper.
- `.env.production.example` contém valores operacionais e modelos, mas deixa segredos sem valor. Runbook orienta arquivo externo 0600, chave pública na VM, identidade privada fora dela, conservação das identidades antigas na rotação e cópia cifrada fora da VM com destino escolhido pelo humano. **Cópia externa efetiva: Não executado nas evidências da jornada**; não há alegação de transferência externa comprovada. LGPD/ANPD foram conferidas como item explícito do humano, sem emitir parecer jurídico nem afirmar contratos celebrados.

## Falhas históricas preservadas

| Execução | Status | Resultado conferido nos logs |
| --- | --- | --- |
| Cadastro inicial | Falhou | `jornada-pytest-r1-email-422.txt`: e-mail `.invalid` recusado com 422. Alteração para `.com` registrada com autorização e hashes. |
| R1 | Falhou | `r1-jornada-pytest.txt`: chat termina `erro`, log `categoria=provider http_status=503`; SSE incremental de 16,0379 s não comprova sucesso do turno. Backup/restauração não alcançados. |
| R2, inclusive pré-ajuste | Falhou | `r2-jornada-pytest.txt` e `r2-pre-ajuste-jornada-pytest.txt`: ingestão `falhou/erro_interno`; chat e recuperação não alcançados. `caddy-logs-r2.txt` não comprova causa interna do worker. |
| R3 | Falhou | `r3-jornada-pytest.txt`: aplicação e linhagem chegam ao backup, que recusa `gemini-embedding-2@3072@fmt-v1`. Restauração não alcançada. |
| R4 | Passou | Jornada completa conforme o teste inspecionado. Não apaga nem reclassifica R1–R3. |

Hash SHA-256 atual do caso: `d12cfd7b0b00abd1c404ea94e6fbb50de9642780bf212d91765075a162848440`, igual ao aprovado na tarefa e ao último hash em `alteracao-caso-r2.txt`. As duas alterações autorizadas estão preservadas; não houve alteração de caso nesta revisão.

## Medições recalculadas

Picos abaixo recalculados dos quatro arquivos `*docker-stats.jsonl`, convertendo GiB para MiB por 1024. Todos conferem com os valores publicados, respeitado o arredondamento.

| Serviço | R1 MiB | R2 MiB | R3 MiB | R4 MiB |
| --- | ---: | ---: | ---: | ---: |
| api | 390,7 | 215,5 | 2406,4 | 2024,448 |
| worker | 785,1 | 618,6 | 589,7 | 483,2 |
| web | 36,23 | 94,99 | 107,5 | 94,82 |
| caddy | 17,66 | 49,49 | 51,68 | 53,14 |
| app-postgres | 48,93 | 54,41 | 69,02 | 70,37 |
| qdrant | 72,61 | 98,13 | 98,64 | 254,9 |

Soma dos picos R4: **2,911 GiB**; combinação dos maiores picos R1–R4: **3,666 GiB**. São somas de máximos por serviço, não pico simultâneo nem medição de toda a memória do host. As 177 linhas da R4 são observações de contêineres em 33 instantes distintos, não 177 ciclos completos de amostragem.

Em `docker-events.jsonl`, pilha `jornada-dst`: primeiro start em `1796240154.933185`, dados saudáveis em `1796240159.967841`, restauração de `1796240160.777230` a `1796240161.158094`, migrate de `1796240161.981081` a `1796240162.783835`, Caddy saudável em `1796240179.196838`. Resultados: dados **5,0347 s**, restauração **0,3809 s**, migração **0,8028 s**, intervalo pós-restauração até Caddy saudável **18,0387 s**, total **24,2637 s**. Backup na origem: **0,3390 s** entre start/die do contêiner.

Precisão documental a ajustar: os 24,26 s terminam no healthcheck administrativo do Caddy (`:2019/config/`), não no término cronometrado das consultas de login/documentos/linhagem, que o teste executa depois. Os 0,34 s medem só o contêiner de backup, excluindo parada/religamento do worker. Descrever esses limites e evitar tratar ~24 s como custo fixo garantido de produção; não foram medidos download externo, aquisição da chave, execução completa do wrapper ou uma massa representativa de produção.

## Limites e encerramento

Revisão por leitura de arquivos e análise local dos logs existentes; jornada, deploy, restauração, chamadas LLM e operações destrutivas: **Não executado nesta revisão**, conforme o despacho. `uv run validar-governanca` inicial: **Passou** (10 mudanças, 39 tarefas, 65 requisitos vivos). Somente este relatório foi criado; nenhum código, teste, runbook ou frontmatter alterado. G4 permanece com o humano/orquestrador conforme a delegação registrada.
