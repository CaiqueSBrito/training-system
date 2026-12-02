# Proposta de ajuste de harness nos casos congelados (T-033 — B2 e B3)

Data: 2026-12-02  
Status: **somente proposta** (nenhum caso congelado nem o frontmatter de `T-033.md` foram editados; aguarda aprovação humana/G3).

## Hashes atuais dos casos congelados (intactos)

| Arquivo | SHA-256 atual |
| --- | --- |
| `infra/tests/test_dep_bd_papeis.py` | `084c063c6b8117f637b882a3f97dbdd4451df56921a19fcda6457c89f79f13f2` |
| `infra/tests/test_dep_top_compose.py` | `d6080728babdb227d01517758af592201458f1f57c91adb73e845aad46a98e92` |
| `infra/tests/test_dep_bkp_backup.py` | `56ce9b31409bba6ee20f12c34621b319de610a020a929759a4ad80f722bc5c1a` |

## Distinção entre erro de harness e comportamento de produto

Os dois pontos abaixo são **defeitos do harness de teste**, não do produto nem da topologia:

1. **B2 — Parada de dependências pelo `--abort-on-container-exit`**: no Docker Compose v2, `docker compose up --abort-on-container-exit --exit-code-from migrate migrate` encerra **todos** os contêineres do projeto (incluindo `app-postgres` e `qdrant`) assim que o serviço one-shot `migrate` termina com código `0`. As etapas seguintes dos próprios testes (`docker compose exec -T app-postgres psql ...`) falham porque o serviço `app-postgres` já foi encerrado pelo comando anterior do teste. Em produção, a subida usa `docker compose up -d --wait` (onde `app-postgres` e `qdrant` permanecem ativos após o `migrate` encerrar com `0`).
2. **B3 — Leitura no host (UID 1000) de artefatos `0700`/`0600` pertencentes a `USER 70:70`**: conforme `design.md §9`, o contêiner `backup` roda como `USER 70:70` e grava o diretório de backup em modo `0700` e os arquivos (`app-postgres.dump`, `qdrant/*.snapshot`, `manifest.json`) em modo `0600`. O teste congelado `test_dep_bkp_backup.py` tenta ler esses arquivos diretamente do processo `pytest` no host (UID 1000), resultando em `PermissionError`. Relaxar `0700`/`0600` ou tornar o backup legível publicamente violaria `design.md §9` e a LGPD; a verificação deve rodar no contexto autorizado (`USER 70:70` do contêiner `backup`, com montagem `:ro`), confirmando inclusive os modos `0700`/`0600` e os hashes SHA-256.

Nenhuma asserção de privilégio (`42501`, `pg_roles`, `role_table_grants`, `23514`, `chat_continuation`, `DROP TABLE` pós-restauração) ou de dependência (`service_completed_successfully` em `test_migracao_com_falha_impede_subida_de_api_e_worker`) é removida ou afrouxada.

---

## Diffs sugeridos

### 1. `infra/tests/test_dep_bd_papeis.py` (B2)

Manter `app-postgres` ativo com `up -d --wait` e executar `migrate` one-shot com `run --rm --no-deps`:

```diff
--- a/infra/tests/test_dep_bd_papeis.py
+++ b/infra/tests/test_dep_bd_papeis.py
@@ -100,14 +100,22 @@ def test_papel_execucao_bloqueia_ddl_truncate_disable_trigger_e_executa_dml_legi
     mig_pass = env["APP_POSTGRES_MIGRATOR_PASSWORD"]
 
     with disposable_compose_project("dep-bd-papeis", env_file) as project:
-        up = run_compose(
+        pg_up = run_compose(
             env_file,
-            ["up", "--abort-on-container-exit", "--exit-code-from", "migrate", "migrate"],
+            ["up", "-d", "--wait", "app-postgres"],
             project=project,
             check=False,
-            timeout=240,
+            timeout=180,
         )
-        assert up.returncode == 0, f"migrate falhou:\nSTDOUT:\n{up.stdout}\nSTDERR:\n{up.stderr}"
+        assert pg_up.returncode == 0, f"app-postgres falhou:\nSTDOUT:\n{pg_up.stdout}\nSTDERR:\n{pg_up.stderr}"
+
+        mig = run_compose(
+            env_file,
+            ["run", "--rm", "--no-deps", "migrate"],
+            project=project,
+            check=False,
+            timeout=180,
+        )
+        assert mig.returncode == 0, f"migrate falhou:\nSTDOUT:\n{mig.stdout}\nSTDERR:\n{mig.stderr}"
 
         # 1. Sondas negativas como papel de execução (todas devem falhar com SQLSTATE 42501)
```

### 2. `infra/tests/test_dep_top_compose.py` (B2)

Mesmo ajuste em `test_migrate_sobe_banco_vazio_ate_head_e_termina_com_zero` (preservando intacto `test_migracao_com_falha_impede_subida_de_api_e_worker`):

```diff
--- a/infra/tests/test_dep_top_compose.py
+++ b/infra/tests/test_dep_top_compose.py
@@ -176,14 +176,22 @@ def test_migrate_sobe_banco_vazio_ate_head_e_termina_com_zero(tmp_path: Path) ->
     env_file = write_env_file(tmp_path, env)
 
     with disposable_compose_project("dep-top-mig", env_file) as project:
-        up = run_compose(
+        pg_up = run_compose(
             env_file,
-            ["up", "--abort-on-container-exit", "--exit-code-from", "migrate", "migrate"],
+            ["up", "-d", "--wait", "app-postgres"],
             project=project,
             check=False,
-            timeout=240,
+            timeout=180,
         )
-        assert up.returncode == 0, f"migrate falhou (exit {up.returncode}):\nSTDOUT:\n{up.stdout}\nSTDERR:\n{up.stderr}"
+        assert pg_up.returncode == 0, f"app-postgres falhou:\nSTDOUT:\n{pg_up.stdout}\nSTDERR:\n{pg_up.stderr}"
+
+        mig = run_compose(
+            env_file,
+            ["run", "--rm", "--no-deps", "migrate"],
+            project=project,
+            check=False,
+            timeout=180,
+        )
+        assert mig.returncode == 0, f"migrate falhou (exit {mig.returncode}):\nSTDOUT:\n{mig.stdout}\nSTDERR:\n{mig.stderr}"
 
         rev_proc = run_compose(
```

### 3. `infra/tests/test_dep_bkp_backup.py` (B2 e B3)

1. **B2**: em Pilha A e Pilha B (`app-postgres` e `qdrant` já sobem antes com `up -d --wait`), trocar `up --abort-on-container-exit --exit-code-from migrate migrate` por `run --rm --no-deps migrate`.
2. **B3**: inspecionar o diretório de backup, os modos `0700`/`0600`, o `manifest.json` e os SHA-256 de `app-postgres.dump` e `qdrant/*.snapshot` usando o contêiner `backup` (`USER 70:70`) com `/backup:ro`, sem alterar permissões do produto:

```diff
--- a/infra/tests/test_dep_bkp_backup.py
+++ b/infra/tests/test_dep_bkp_backup.py
@@ -183,7 +183,7 @@ def test_backup_gera_manifesto_e_restauracao_em_pilha_nova_devolve_dados(tmp_pat
 
         mig_a = run_compose(
             env_file,
-            ["up", "--abort-on-container-exit", "--exit-code-from", "migrate", "migrate"],
+            ["run", "--rm", "--no-deps", "migrate"],
             project=project_a,
             check=False,
             timeout=180,
@@ -235,23 +235,44 @@ def test_backup_gera_manifesto_e_restauracao_em_pilha_nova_devolve_dados(tmp_pat
         )
         assert bkp.returncode == 0, f"Serviço backup falhou:\nSTDOUT:\n{bkp.stdout}\nSTDERR:\n{bkp.stderr}"
 
-    # Pilha A já foi destruída (`down -v`); confere os artefatos gerados em disco
-    subdirs = [p for p in backup_root.iterdir() if p.is_dir()]
-    assert len(subdirs) == 1, f"Esperado 1 diretório de backup em {backup_root}, encontrados: {subdirs}"
-    backup_dir = subdirs[0]
-
-    pg_dump = backup_dir / "app-postgres.dump"
-    manifest_path = backup_dir / "manifest.json"
-    snapshots = [p for p in backup_dir.rglob("*.snapshot") if p.is_file() and p.stat().st_size > 0]
-    assert pg_dump.is_file() and pg_dump.stat().st_size > 0, "app-postgres.dump ausente ou vazio"
-    assert manifest_path.is_file() and manifest_path.stat().st_size > 0, "manifest.json ausente ou vazio"
-    assert snapshots, f"Nenhum snapshot do Qdrant (*.snapshot) gerado em {backup_dir}"
-
-    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
-    manifest_text = json.dumps(manifest)
-    assert _sha256_file(pg_dump) in manifest_text, "SHA-256 de app-postgres.dump ausente ou divergente no manifest.json"
-    for snap in snapshots:
-        assert _sha256_file(snap) in manifest_text, f"SHA-256 de {snap.name} ausente ou divergente no manifest.json"
+    # Pilha A já foi destruída (`down -v`); confere os artefatos e permissões 0700/0600 sob USER 70:70 (:ro)
+    audit_backup_sh = (
+        "set -eu; "
+        "dirs=$(find /backup -mindepth 1 -maxdepth 1 -type d); "
+        "test \"$(printf '%s\\n' \"$dirs\" | grep -c .)\" -eq 1; "
+        "d=\"$dirs\"; "
+        "test \"$(stat -c '%a' \"$d\")\" = '700'; "
+        "test -s \"$d/app-postgres.dump\" && test \"$(stat -c '%a' \"$d/app-postgres.dump\")\" = '600'; "
+        "test -s \"$d/manifest.json\" && test \"$(stat -c '%a' \"$d/manifest.json\")\" = '600'; "
+        "snaps=$(find \"$d/qdrant\" -type f -name '*.snapshot'); "
+        "test -n \"$snaps\"; "
+        "for f in \"$d/app-postgres.dump\" $snaps; do "
+        "  test -s \"$f\" && test \"$(stat -c '%a' \"$f\")\" = '600'; "
+        "  sha=$(sha256sum \"$f\" | awk '{print $1}'); "
+        "  jq -e --arg s \"$sha\" '.files | to_entries | any(.value == $s)' \"$d/manifest.json\" >/dev/null; "
+        "done; "
+        "basename \"$d\""
+    )
+    audit = run_compose(
+        env_file,
+        [
+            "run",
+            "--rm",
+            "--no-deps",
+            "-v",
+            f"{backup_root}:/backup:ro",
+            "--entrypoint",
+            "sh",
+            "backup",
+            "-c",
+            audit_backup_sh,
+        ],
+        profiles=("ops",),
+        check=False,
+        timeout=60,
+    )
+    assert audit.returncode == 0, f"Auditoria de backup (0700/0600 + SHA-256) falhou:\nSTDOUT:\n{audit.stdout}\nSTDERR:\n{audit.stderr}"
+    backup_dir_name = audit.stdout.strip().splitlines()[-1]
 
     # --- Pilha B: nova e vazia; restaura via serviço backup (`restaurar.sh`) + `migrate` e confere os dados ---
     with disposable_compose_project("dep-bkp-dst", env_file, profiles=("ops",)) as project_b:
@@ -273,7 +294,7 @@ def test_backup_gera_manifesto_e_restauracao_em_pilha_nova_devolve_dados(tmp_pat
                 f"{backup_root}:/backup:ro",
                 "backup",
                 "restaurar.sh",
-                f"/backup/{backup_dir.name}",
+                f"/backup/{backup_dir_name}",
             ],
             project=project_b,
             profiles=("ops",),
@@ -286,7 +307,7 @@ def test_backup_gera_manifesto_e_restauracao_em_pilha_nova_devolve_dados(tmp_pat
 
         mig_b = run_compose(
             env_file,
-            ["up", "--abort-on-container-exit", "--exit-code-from", "migrate", "migrate"],
+            ["run", "--rm", "--no-deps", "migrate"],
             project=project_b,
             check=False,
             timeout=180,
```

## Critério de retomada após aprovação

1. `frontend` adiciona `output: "standalone"` em `apps/web/next.config.ts` (B1).
2. Humano/coordenador autoriza os diffs acima e atualiza `casos_aprovados` no frontmatter de `T-033.md` (B2/B3).
3. T-033 executa a prova focal final (`uv run pytest infra/tests`), registra evidências em `evidencias/T-033/` (`pytest.txt`, `casos-intactos.txt`, `validador.txt`, `relatorio.md`) e reporta `worker_done`.
