# Reavaliação independente Anthropic — T-035 (R6)

Data: 2026-12-03. Autor: google. Revisor: anthropic, que substitui o revisor openai (dispatch Orca `ctx_be81a69f4067`).
Base: commit `f7c2a1e` (`docs(operacao): reversão do runbook usa o mesmo preparo seguro da chave age`). As alterações pendentes na árvore de trabalho estão em T-040 e em `packages/observability` e não tocam nos artefatos revisados aqui.
Esta reavaliação parte da anterior (`reavaliacao-anthropic-r5.md`), que encontrou A1 (Alta) em §9.2 e os ajustes A2 e A3 (Baixa).

**Veredito final: Passou.** A1 foi corrigido, e A2 e A3 também. Com isso, DEP-RUN-001, DEP-PRX-001 e DEP-BKP-001 ficam com status Passou. O aceite (G4) continua com o humano.

## Achados anteriores

| Achado | Status | Fundamentação |
| --- | --- | --- |
| A1 — §9.2 com `/tmp/backup-age.key` e sem preparo para o UID 70 | **Corrigido** | `deploy.md:400`–411 já não tem bloco de comando próprio. A seção manda "reutilizar exatamente os passos 1 a 4 da seção 7.4" com `<backup_pre_atualizacao>`: chave em `/run/training-restore/backup-age.key` com `0400` e dono `70:70`, num diretório `0700` `70:70`; conferência prévia pelo UID 70 com saída 0 exigida antes de qualquer passo destrutivo; `restaurar-host.sh` com `CONFIRM_WIPE_VOLUMES=SIM` e a chave preparada; destruição com `shred -u`/`rm -f` e `rmdir`. Ao final, pede para confirmar login, documentos e linhagem. `grep` não encontra `/tmp/backup-age.key` no runbook. As três chamadas a `restaurar-host.sh` (linhas 273, 295 e 408) estão em 7.4 ou remetem a 7.4. |
| A2 — tabela do RTO não decompunha o total | **Corrigido** | Linhas novas, recalculadas a partir de `docker-events.jsonl` (`jornada-dst`): dados `healthy` até o início do `backup`, 0,81 s (`…159,968` → `…160,777`); `restaurar.sh`, 0,38 s; fim do `restaurar.sh` até o fim do `migrate`, 1,63 s (`…161,158` → `…162,784`, com 0,82 s de orquestração e 0,80 s de `migrate`); fim do `migrate` até o Caddy `healthy`, 16,41 s (`…162,784` → `…179,197`). Soma: 5,03 + 0,81 + 0,38 + 1,63 + 16,41 = **24,26 s**, igual ao total. Os limites da medição da R5 foram mantidos. |
| A3 — prova R5 sem script | **Corrigido** | `procedimentos-r5.sh` (240 linhas) foi anexado e a sua saída corresponde a `procedimentos-r5.txt`. A conferência prévia (linhas 122 e 146) usa o mesmo `age -d -i /run/secrets/backup-age.key …app-postgres.dump.age` montado `:ro` do runbook. A rotação (linha 184) usa, byte a byte, a string `sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" exec psql … "\\password $APP_POSTGRES_APP_USER"'` de §8.1, e o prompt é dirigido por pty. O script não usa segredos reais e as pilhas descartáveis são removidas no `cleanup`. |

## Limites restantes da prova (não bloqueiam)

- A chave foi instalada por um contêiner root (`chown 70:70`, `chmod 0700/0400`, linha 136), e não por `sudo install -o 70 -g 70 -m 0400` como no runbook. O estado final provado (`dir 700 70:70`, `file 400 70:70`) é o mesmo. O comando `install` do host não foi executado.
- O wrapper `restaurar-host.sh` continua sem execução de ponta a ponta com a chave em arquivo. A prova chamou `restaurar.sh` com a mesma montagem `:ro`, que é o ponto onde a falha acontecia. A conferência de leitura pelo UID 70 dentro do próprio wrapper, antes de qualquer `down`, fica como recomendação ao dono da T-033.
- Nas conferências 2C e 2D, a prova passa as senhas descartáveis de teste por `docker compose exec -e PGPASSWORD=…`. Isso é aceitável em teste e não aparece no procedimento do runbook.

## Teste novo `infra/tests/test_dep_runbook_consistencia.py`

- SHA-256: `4d7431c08cb1997d9b791ab2b2eeb033cf40a5de8a6cf5b37529a1f3e842f7d6`, igual ao registrado em `casos_aprovados` da T-035.
- O teste cobre o que A1 pedia:
  - ausência de `/tmp/backup-age.key`;
  - em cada bloco que chama `restaurar-host.sh`: chave em `/run/training-restore`, `install` 0700/0400 70:70 e `age -d` antes da chamada, `shred -u` depois;
  - §9.2 remetendo a 7.4, sem bloco de comando próprio;
  - §8.1 com a forma segura e sem `PASSWORD '<…'` nem `$APP_POSTGRES_ADMIN_USER` expandido no host.
- O teste é textual: protege o runbook contra regressões, mas não executa os comandos.
- O caso foi aprovado no G3 "por delegação do humano", a mesma frase usada antes na tarefa. Registro isso só como dado de governança: a validade dessa delegação para casos novos cabe ao humano no G4.

## Requisitos

| Requisito | Status | Fundamentação |
| --- | --- | --- |
| DEP-RUN-001 | **Passou** | O runbook cobre provisionamento, segredos sem valor, primeira subida, atualização, reversão (9.1 e 9.2), backup, restauração, rotação e LGPD/cláusulas-padrão da ANPD. Este último aparece como item obrigatório do controlador humano, sem parecer jurídico. Os comandos conferem com os artefatos, conforme verificado na R5. Nenhum artefato de `infra/` mudou desde então, salvo o teste novo. Os procedimentos de chave e de senha foram provados na R5. A jornada completa foi executada uma vez (R4). |
| DEP-PRX-001 | **Passou** | Sem mudança desde a R5: `flush_interval -1`, timeouts de 300 s, nenhum `encode` em `/api/*`, redirecionamento para HTTPS, HSTS e SSE incremental em `sse-timings.json`. |
| DEP-BKP-001 | **Passou** | Backup cifrado com age e restauração em pilha nova, com contas, documento pronto e linhagem (R4). A restauração com a chave em arquivo legível pelo UID 70 foi provada na R5. A cópia para fora da VM segue **Não executado** e é item do humano. |

## Conferências executadas

- `uv run pytest infra/tests/test_dep_jornada_prod.py infra/tests/test_dep_runbook_consistencia.py -m "not jornada_prod"` (execução única): **Passou** (6 testes passaram e 1 ficou desmarcado). O resultado confere com `pytest-runbook.txt`.
- `uv run validar-governanca`: **Passou** (10 mudanças, 41 tarefas, 65 requisitos).
- SHA-256 dos dois casos congelados: confere (`d12cfd7b…848440` e `4d7431c0…42f7d6`).
- Contêineres, jornada e prova focal: **Não executado**, conforme o despacho.

Só este arquivo foi criado. Nenhum outro arquivo foi alterado.
