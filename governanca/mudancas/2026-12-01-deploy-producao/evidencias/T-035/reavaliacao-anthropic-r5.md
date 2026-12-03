# Reavaliação independente Anthropic — T-035 (R5)

Data: 2026-12-03. Autor da implementação: google. Revisor: anthropic, que substitui o revisor openai, indisponível (dispatch Orca `ctx_a6e0cf5040a5`).
Base: HEAD `a5a6f14`, com o `docs/operacao/deploy.md` da R5 ainda **não commitado** na árvore de trabalho. Revisão feita por leitura. Nenhum contêiner foi executado.

**Veredito: Falhou em DEP-RUN-001.** A R2 (rotação de senha) foi corrigida, e o mesmo vale para a precisão do RTO. A R1 (chave age) foi corrigida na seção 7.4, mas o mesmo defeito continua no procedimento de reversão da seção 9.2. DEP-PRX-001 e DEP-BKP-001 seguem com status Passou.

## Achados

### A1 — Alta: a reversão da seção 9.2 repete o defeito R1

- Referência: `docs/operacao/deploy.md:403`–408.
- A seção 9.2 ("Com migração de esquema aplicada pela versão nova") continua chamando `restaurar-host.sh` com `BACKUP_AGE_IDENTITY_FILE=/tmp/backup-age.key`. Ela não instala a chave com dono `70:70` e modo `0400`, não faz a conferência prévia de decifragem pelo UID 70 e não destrói a chave depois. Também não remete à seção 7.4.
- `restaurar-host.sh:21` só confere se o arquivo existe. As linhas 67–77 já derrubam a pilha e apagam os três volumes de dados antes de o UID 70 tentar ler a chave, nas linhas 90–95. A falha `permission denied`, reproduzida no controle negativo `[1A]` de `procedimentos-r5.txt`, aparece então com os dados já apagados. É exatamente o cenário da R1.
- Esse é o caminho de restauração mais provável na operação: uma atualização com migração que falhou. Por isso a R1 não pode ser considerada corrigida no runbook inteiro.
- Correção pedida: em 9.2, mandar seguir os passos 1–4 da seção 7.4 (instalação 70:70/0400, conferência prévia, restauração e destruição da chave), com o caminho `/run/training-restore/backup-age.key`, em vez do bloco com `/tmp/backup-age.key`. Não é preciso nova prova focal, porque o procedimento já foi provado na R5. Basta alterar o texto.

### A2 — Baixa: as linhas da tabela do RTO não decompõem o total

- Referência: `docs/operacao/deploy.md:322`–328.
- Recalculado a partir de `docker-events.jsonl` (`jornada-dst`):
  - `restaurar.sh` termina (`die backup`) em `…161,158`;
  - `migrate` vai de `…161,981` a `…162,784`;
  - o Caddy fica `healthy` em `…179,197`.
- A linha "Subida de api, worker, web e caddy após término do restaurar.sh" mede 18,04 s e **já inclui** os 0,80 s do `migrate`, que também têm linha própria. Além disso, o intervalo de **0,81 s** entre os dados ficarem saudáveis (`…159,968`) e o início do `restaurar.sh` (`…160,777`) não aparece em nenhuma linha.
- As linhas somam 24,25 s por coincidência. O total de 24,26 s e os limites da medição estão corretos.
- Correção sugerida: na linha de 18,04 s, escrever "incluindo `migrate`" e acrescentar a linha de 0,81 s, ou trocar a linha por api/web/caddy depois do `migrate` (16,41 s). Isso não bloqueia a aprovação.

### A3 — Baixa: a prova R5 guarda só a saída, sem o script

- `procedimentos-r5.txt` registra a saída da prova, mas o script executado não está versionado nem anexado.
- Não dá para confirmar que os comandos rodados são exatamente os da seção 7.4, passo 2, e da seção 8.1, passo 1. A saída é coerente com eles: modos `700 70:70` e `400 70:70`, `PREFLIGHT_OK` pelo UID 70, prompt do `\password` e papel configurável `custom_app_r5`.
- O passo `[1D]` executou `restaurar.sh` com a chave montada `:ro`, não `restaurar-host.sh`. Não há sinal de `down --remove-orphans` nem de remoção de volumes na saída. A camada do contêiner, que era onde a falha acontecia, foi provada. O wrapper do host continua sem execução de ponta a ponta.
- Sugestão: anexar o script à pasta de evidências. Isso não bloqueia a aprovação.

### Observações, sem status de achado

- Seção 7.4, passo 1: a cópia transferida para a VM é apagada com `rm -f`, e não com `shred -u` como no passo 4.
- `restaurar-host.sh` poderia conferir, antes da linha 67, se o UID 70 consegue ler a chave. Isso falharia antes de qualquer operação destrutiva, sem depender da disciplina do operador. A mudança é do dono da T-033 (rag-backend/infra) e fica como recomendação.
- `\password $APP_POSTGRES_APP_USER` funciona com nomes de papel simples. Um nome com maiúsculas ou caracteres especiais exigiria aspas de identificador. Os valores do `.env.production.example` são simples.

## Achados da revisão openai

| Achado | Status | Fundamentação |
| --- | --- | --- |
| R1 — chave age legível só pelo UID 70, com conferência prévia e destruição | **Corrigido em parte** (7.4 sim, 9.2 não; ver A1) | 7.4 instala a chave com `install -d -o 70 -g 70 -m 0700 /run/training-restore` e `install -o 70 -g 70 -m 0400`, sem leitura para grupo ou outros. A conferência prévia usa o serviço `backup` (`USER 70:70`, Dockerfile:15), com `--no-deps`, a mesma montagem `:ro` do wrapper e `age -d` do dump alvo, e pede saída 0 antes do passo destrutivo. A destruição usa `shred -u` com `rm -f` de reserva e `rmdir`. Como `/run` é tmpfs, a chave some no reboot. O controle negativo (0600 do operador → `permission denied`) e o positivo (`PREFLIGHT_OK`, restauração e conferência de alembic 0008 e da coleção com `@`) estão em `procedimentos-r5.txt`. |
| R2 — rotação de senha do Postgres | **Corrigido** | `sh -c '…'` entre aspas simples: o host não expande nada. Dentro do contêiner, `"\\password …"` vira `\password <papel>`. `POSTGRES_USER`, `POSTGRES_PASSWORD` e `APP_POSTGRES_{APP,MIGRATOR,BACKUP}_USER` existem no ambiente do `app-postgres` (`compose.prod.yaml`, serviço `app-postgres`). A senha nova é lida pelo prompt sem eco do psql e vai ao servidor só como hash SCRAM. Assim, a senha nova não vai para argv nem para o histórico do shell, e a senha de administrador fica só no ambiente do processo. O papel é selecionado pela variável configurada, sem `training_app` fixo. Os passos 2–3 (atualizar o arquivo e recriar os consumidores) continuam. A prova traz host sem as variáveis, papel personalizado, senha antiga recusada e senha nova aceita. |
| Precisão do RTO (24,26 s) | **Corrigido** (com a nota A2) | O total vai do `start` dos dados ao healthcheck `:2019/config/` do Caddy. Os itens fora da medição estão listados: parada da pilha anterior, download externo, chave, consultas pós-restauração e massa de produção. O backup de 0,34 s aparece só como contêiner, sem a parada do worker. Há o alerta de que o valor não é custo fixo garantido. A memória virou "soma de máximos, não pico simultâneo", e as 177 observações em 33 instantes também conferem. |

## Requisitos no conjunto

| Requisito | Status | Fundamentação |
| --- | --- | --- |
| DEP-RUN-001 | **Falhou** | O runbook cobre provisionamento, segredos sem valor (`.env.production.example` só traz valores operacionais e de modelo; os segredos ficam vazios), primeira subida, atualização, reversão (9.1 e 9.2), backup, restauração, rotação e LGPD/cláusulas-padrão da ANPD. A seção 2 trata esse último item como obrigação exclusiva do controlador humano, sem parecer jurídico. Os comandos conferem com os artefatos: `compose.prod.yaml` (perfil `ops`, serviço `backup`, variáveis do `app-postgres`), `restaurar-host.sh`, `restaurar.sh` (`BACKUP_AGE_IDENTITY_FILE` em arquivo montado), `backup-host.sh`, unidades systemd, `Caddyfile` e `migrar.py`. A jornada completa foi executada uma vez (R4). O que falha é a reversão 9.2, que leva à perda de disponibilidade com os volumes já apagados (A1). |
| DEP-PRX-001 | **Passou** | Nada mudou em `Caddyfile` desde a R4. O único diff em `compose.prod.yaml` desde `129fd6b` é de memória do perfil langfuse. `/api/*` tem `flush_interval -1` e timeouts de 300 s, acima dos 180 + 120 do turno, e não usa `encode` (a compressão fica só no `handle` da web). HTTP redireciona e o HSTS está presente. O SSE incremental foi provado em `sse-timings.json` (67,82 s entre o primeiro progresso e o final). |
| DEP-BKP-001 | **Passou** | Backup cifrado com age e restauração em pilha nova, com contas, documento pronto e linhagem (R4, `jornada-pytest.txt` com 1 teste passando). A R5 acrescenta a restauração pelo caminho de chave em arquivo montado, legível só pelo UID 70. A cópia efetiva para fora da VM segue **Não executado** e é item do humano. O defeito A1 é do runbook (DEP-RUN-001), não do mecanismo de backup e restauração. |

## Conferências executadas nesta reavaliação

- `uv run pytest infra/tests/test_dep_jornada_prod.py -k runbook`: **Passou**. Os 2 testes estáticos do runbook passaram sobre o `deploy.md` da R5, e a jornada ficou desmarcada.
- `uv run validar-governanca`: **Passou** (10 mudanças, 41 tarefas, 65 requisitos).
- SHA-256 de `infra/tests/test_dep_jornada_prod.py`: `d12cfd7b…848440`, igual ao aprovado.
- Recálculo do RTO a partir de `docker-events.jsonl`: confere com 24,26 s (ver A2).
- Jornada, contêineres, prova focal e operações destrutivas: **Não executado**, conforme o despacho.

Só este arquivo foi criado. Nenhum runbook, código, teste ou frontmatter foi alterado. O aceite (G4) continua com o humano.
