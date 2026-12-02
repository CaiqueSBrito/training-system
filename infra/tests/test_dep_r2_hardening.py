"""Verificações R2 da T-033 — achados OpenAI (R1–R5) e segurança (M1–M5, B1–B10, B12)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

import pytest
import yaml

from conftest import (
    BACKUP_SCRIPT,
    CADDYFILE,
    COMPOSE_PROD,
    DOCKERIGNORE_ROOT,
    INFRA_DIR,
    POSTGRES_INITDB_SCRIPT,
    REPO_ROOT,
    RESTORE_SCRIPT,
    WEB_DOCKERFILE,
    disposable_compose_project,
    ensure_api_image_built,
    resolve_compose_config,
    run_compose,
    sample_prod_env,
    write_env_file,
)

COMPOSE_LANGFUSE = INFRA_DIR / "compose.langfuse.yaml"
BACKUP_DOCKERFILE = INFRA_DIR / "backup" / "Dockerfile"
RESTORE_HOST_SCRIPT = INFRA_DIR / "backup" / "restaurar-host.sh"

LANGFUSE_SECRETS = (
    "LANGFUSE_POSTGRES_PASSWORD",
    "LANGFUSE_SALT",
    "LANGFUSE_ENCRYPTION_KEY",
    "LANGFUSE_CLICKHOUSE_PASSWORD",
    "LANGFUSE_REDIS_AUTH",
    "LANGFUSE_MINIO_ROOT_PASSWORD",
    "LANGFUSE_NEXTAUTH_SECRET",
)


def test_r2_m2_langfuse_sem_segredos_padrao_e_redis_sem_senha_em_cli(tmp_path: Path) -> None:
    """R2/M2: nenhum segredo com fallback changeme/zeros; Redis usa arquivo de configuração."""
    raw_text = COMPOSE_PROD.read_text(encoding="utf-8")
    assert "changeme" not in raw_text, "compose.prod.yaml não pode conter fallback 'changeme'"
    assert "00000000000000000000000000000000" not in raw_text, "compose.prod.yaml não pode conter chave zero padrão"

    for missing in LANGFUSE_SECRETS:
        env = sample_prod_env(**{missing: None})
        env_file = write_env_file(tmp_path, env, name=f".env.missing.{missing}")
        res = run_compose(
            env_file,
            ["config"],
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=60,
        )
        combined = f"{res.stdout}\n{res.stderr}"
        assert res.returncode != 0, f"compose.langfuse.yaml aceitou ausência de {missing} no perfil langfuse"
        assert missing in combined, f"Erro não nomeou {missing}:\n{combined}"

    resolved = resolve_compose_config(tmp_path, profiles=("langfuse",))
    redis_svc = resolved["services"]["redis"]
    redis_cmd = " ".join(redis_svc.get("command") or [])
    assert "--requirepass" not in redis_cmd, f"Redis não deve passar --requirepass na CLI: {redis_cmd}"


def test_r4_overlay_langfuse_conecta_api_e_worker_e_base_segue_isolada(tmp_path: Path) -> None:
    """R4: overlay compose.langfuse.yaml injeta rede observability e variáveis em api/worker; base segue sem elas."""
    assert COMPOSE_LANGFUSE.is_file(), f"Arquivo ausente: {COMPOSE_LANGFUSE.relative_to(REPO_ROOT)}"

    base = resolve_compose_config(tmp_path)
    for svc in ("api", "worker"):
        assert "observability" not in (base["services"][svc].get("networks") or {})
        assert "LANGFUSE_HOST" not in (base["services"][svc].get("environment") or {})

    env_file = write_env_file(tmp_path, sample_prod_env())
    res = run_compose(
        env_file,
        ["config"],
        extra_files=(COMPOSE_LANGFUSE,),
        profiles=("langfuse",),
        check=False,
        timeout=60,
    )
    assert res.returncode == 0, f"compose com overlay langfuse falhou:\n{res.stdout}\n{res.stderr}"
    merged = yaml.safe_load(res.stdout)
    for svc in ("api", "worker"):
        assert "observability" in merged["services"][svc]["networks"], f"{svc} deve entrar na rede observability"
        env_map = merged["services"][svc]["environment"]
        assert env_map.get("LANGFUSE_HOST") == "http://langfuse-web:3000"
        assert env_map.get("LANGFUSE_TRACING_ENVIRONMENT") == "production"
        assert env_map.get("LANGFUSE_PUBLIC_KEY")
        assert env_map.get("LANGFUSE_SECRET_KEY")
        assert env_map.get("LANGFUSE_RELEASE") == sample_prod_env()["IMAGE_TAG"]


def test_r5_b10_backup_dockerfile_fixa_versoes_curl_jq_age() -> None:
    """R5/B10: infra/backup/Dockerfile fixa versões exatas de curl, jq e age."""
    text = BACKUP_DOCKERFILE.read_text(encoding="utf-8")
    for pkg in ("curl", "jq", "age"):
        assert re.search(rf"\b{pkg}=[0-9][0-9A-Za-z._-]*", text), f"Pacote {pkg} sem versão fixada em backup/Dockerfile"


def test_m3_m4_m5_b1_b2_b3_b4_b5_b6_b7_b12_endurecimento_estatico(tmp_path: Path) -> None:
    """M3, M4, M5, B1–B7, B12: conferência estática das correções de segurança da R2."""
    # M3: .dockerignore recursivo com **/ e sem .dockerignore por app
    di = DOCKERIGNORE_ROOT.read_text(encoding="utf-8")
    for pattern in ("**/.env", "**/.env.*", "!**/.env*.example", "**/node_modules", "**/.venv", "**/__pycache__", "**/*.pyc"):
        assert pattern in di, f"Padrão recursivo ausente em .dockerignore: {pattern}"
    for app in ("api", "worker", "web"):
        assert not (REPO_ROOT / "apps" / app / ".dockerignore").exists(), f"apps/{app}/.dockerignore sem efeito deve ser removido"

    # M4: Node >= 22.16 (acima de 22.15.0 com CVE-2025-23166)
    web_df = WEB_DOCKERFILE.read_text(encoding="utf-8")
    assert "node:22.15.0" not in web_df, "apps/web/Dockerfile ainda usa node:22.15.0 vulnerável"
    assert re.search(r"node:22\.(1[6-9]|[2-9][0-9])\.[0-9]+-bookworm-slim@sha256:", web_df)

    # B1/B2: Caddyfile bloqueia /openapi.json, limita web a 1MiB e idle 2m
    caddy_txt = CADDYFILE.read_text(encoding="utf-8")
    assert "@oa path /openapi.json" in caddy_txt and "respond @oa 404" in caddy_txt
    assert "max_size 1MiB" in caddy_txt
    assert "idle 2m" in caddy_txt

    # M5, B3, B4, B5, B6, B7 no compose resolvido
    resolved = resolve_compose_config(tmp_path, profiles=("ops", "langfuse"))
    services = resolved["services"]

    # M5: rotação de logs em todos os serviços e --no-access-log no Uvicorn
    for name, cfg in services.items():
        log_cfg = cfg.get("logging") or {}
        opts = log_cfg.get("options") or {}
        assert opts.get("max-size") == "10m", f"{name} sem logging max-size: 10m"
        assert str(opts.get("max-file")) == "5", f"{name} sem logging max-file: 5"

    api_cmd = " ".join(services["api"].get("command") or [])
    assert "--no-access-log" in api_cmd, "api deve usar --no-access-log (M5)"

    # B3: ip_range da rede edge fora do IP fixo do caddy (172.30.10.10)
    edge_ipam = resolved["networks"]["edge"]["ipam"]["config"][0]
    assert edge_ipam.get("ip_range") == "172.30.10.128/25"

    # B4: web sem TRAINING_API_ORIGIN em produção
    assert "TRAINING_API_ORIGIN" not in (services["web"].get("environment") or {})

    # B5: endurecimento de qdrant, app-postgres, backup, caddy e langfuse
    assert "-unprivileged@sha256:" in str(services["qdrant"]["image"])
    assert services["qdrant"].get("read_only") is True
    assert services["backup"].get("read_only") is True
    assert services["caddy"].get("read_only") is True
    for name, cfg in services.items():
        assert "ALL" in (cfg.get("cap_drop") or []), f"{name} deve definir cap_drop: [ALL] (B5)"
        assert "no-new-privileges:true" in (cfg.get("security_opt") or []), f"{name} deve definir no-new-privileges:true (B5)"

    # B6: QDRANT_API_KEY obrigatória em qdrant, api, worker e backup
    assert services["qdrant"]["environment"].get("QDRANT__SERVICE__API_KEY")
    for svc in ("api", "worker", "backup"):
        assert services[svc]["environment"].get("QDRANT_API_KEY")

    # B7: backup usa papel de backup somente leitura (não migrador)
    sample = sample_prod_env()
    assert services["backup"]["environment"]["PGUSER"] == sample["APP_POSTGRES_BACKUP_USER"]
    assert services["backup"]["environment"]["PGPASSWORD"] == sample["APP_POSTGRES_BACKUP_PASSWORD"]

    # B12 e B7 no initdb
    initdb_txt = POSTGRES_INITDB_SCRIPT.read_text(encoding="utf-8")
    assert "pg_read_all_data" in initdb_txt
    assert "REVOKE CONNECT, TEMPORARY ON DATABASE postgres FROM PUBLIC" in initdb_txt
    assert "REVOKE CONNECT, TEMPORARY ON DATABASE template1 FROM PUBLIC" in initdb_txt
    assert "pg_hba.conf" in initdb_txt and "reject" in initdb_txt


def test_r3_b8_b9_restaurar_host_preserva_caddy_e_valida_image_tag(tmp_path: Path) -> None:
    """R3/B8/B9: restaurar-host.sh não usa down -v, remove só os 3 volumes de dados e valida SHA-1 de 40 hex."""
    script_txt = RESTORE_HOST_SCRIPT.read_text(encoding="utf-8")
    non_comment_lines = "\n".join(
        line for line in script_txt.splitlines() if not line.lstrip().startswith("#")
    )
    assert "down -v" not in non_comment_lines, "restaurar-host.sh não pode usar down -v (R3/B8)"
    assert "caddy_data" not in script_txt or "preservados" in script_txt
    for vol in ("app_postgres_data", "qdrant_data", "qdrant_snapshots"):
        assert vol in script_txt

    # Prova real de rejeição de image_tag inválido (B9) antes de tocar em qualquer volume
    bkp_dir = tmp_path / "backups" / "20261202T000000Z"
    bkp_dir.mkdir(parents=True)
    (bkp_dir / "manifest.json").write_text(json.dumps({"image_tag": "latest", "files": {}}), encoding="utf-8")
    key_file = tmp_path / "dummy.key"
    key_file.write_text("AGE-SECRET-KEY-1DUMMY\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "BACKUP_HOST_DIR": str(tmp_path / "backups"),
            "BACKUP_AGE_IDENTITY_FILE": str(key_file),
            "CONFIRM_WIPE_VOLUMES": "SIM",
        }
    )
    proc = subprocess.run(
        [str(RESTORE_HOST_SCRIPT), "20261202T000000Z"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode != 0
    assert "image_tag" in f"{proc.stdout}\n{proc.stderr}"


@pytest.mark.stack
def test_r1_retencao_semanal_preserva_4_domingos_no_alpine(tmp_path: Path) -> None:
    """R1: prova real no contêiner Alpine backup preservando 7 diários + 4 domingos semanais."""
    env_file = write_env_file(tmp_path, sample_prod_env())
    build = run_compose(env_file, ["build", "backup"], profiles=("ops",), check=False, timeout=600)
    assert build.returncode == 0, f"Build backup falhou:\n{build.stdout}\n{build.stderr}"

    bkp_dir = tmp_path / "retention"
    bkp_dir.mkdir(mode=0o777)
    os.chmod(bkp_dir, 0o777)

    # 7 diários recentes (20261201..20261125) + 4 domingos anteriores (20261122, 20261115, 20261108, 20261101)
    # + 1 domingo extra antigo (20261025, deve ser removido) + 2 dias úteis antigos (20261124, 20261123, devem ser removidos)
    daily_7 = [
        "20261201T030000Z",
        "20261130T030000Z",
        "20261129T030000Z",  # domingo dentro dos 7 diários
        "20261128T030000Z",
        "20261127T030000Z",
        "20261126T030000Z",
        "20261125T030000Z",
    ]
    weekly_4_sundays = [
        "20261122T030000Z",  # domingo 1
        "20261115T030000Z",  # domingo 2
        "20261108T030000Z",  # domingo 3
        "20261101T030000Z",  # domingo 4
    ]
    should_prune = [
        "20261124T030000Z",  # terça antiga
        "20261123T030000Z",  # segunda antiga
        "20261025T030000Z",  # 5º domingo antigo (excede BACKUP_KEEP_WEEKLY=4)
    ]

    retention_script = (
        "set -euo pipefail; set -f; "
        "BACKUP_DIR=/backup; BACKUP_KEEP_DAILY=7; BACKUP_KEEP_WEEKLY=4; "
        + "".join(
            f"mkdir -p /backup/{d} && printf '{{\"files\":{{\"a\":\"b\"}}}}' > /backup/{d}/manifest.json; "
            for d in (*daily_7, *weekly_4_sundays, *should_prune)
        )
        # Extrai e executa exatamente a função day_of_week_yyyymmdd e o bloco de retenção do backup.sh real
        + "eval \"$(sed -n '/^day_of_week_yyyymmdd()/,/^}/p' /usr/local/bin/backup.sh)\"; "
        + "eval \"$(sed -n '/^# 4\\. Retenção portável/,/^done$/p' /usr/local/bin/backup.sh)\"; "
        + "ls -1 /backup | sort"
    )

    with disposable_compose_project("dep-r1-ret", env_file, profiles=("ops",)) as project:
        proc = run_compose(
            env_file,
            [
                "run",
                "--rm",
                "--no-deps",
                "-v",
                f"{bkp_dir}:/backup",
                "--entrypoint",
                "sh",
                "backup",
                "-c",
                retention_script,
            ],
            project=project,
            profiles=("ops",),
            check=False,
            timeout=60,
        )
    assert proc.returncode == 0, f"Sonda R1 falhou:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    remaining = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    expected = sorted((*daily_7, *weekly_4_sundays))
    assert remaining == expected, f"Retenção semanal incorreta:\nEsperado: {expected}\nObtido:   {remaining}"


@pytest.mark.stack
def test_m1_restaurar_recusa_manifesto_sem_files_e_colecao_traversal(tmp_path: Path) -> None:
    """M1: restaurar.sh falha quando .files está ausente ou quando .collections contém path traversal."""
    env_file = write_env_file(tmp_path, sample_prod_env())
    bkp_root = tmp_path / "bad_backups"
    bkp_root.mkdir(mode=0o777)
    os.chmod(bkp_root, 0o777)

    case_no_files = bkp_root / "no_files"
    case_no_files.mkdir()
    (case_no_files / "manifest.json").write_text(json.dumps({"collections": [], "qdrant_version": "1.20.2"}), encoding="utf-8")

    case_traversal = bkp_root / "traversal"
    case_traversal.mkdir()
    (case_traversal / "app-postgres.dump.age").write_bytes(b"fake")
    import hashlib

    fake_sha = hashlib.sha256(b"fake").hexdigest()
    (case_traversal / "manifest.json").write_text(
        json.dumps(
            {
                "collections": ["../escape"],
                "qdrant_version": "1.20.2",
                "files": {"app-postgres.dump.age": fake_sha},
            }
        ),
        encoding="utf-8",
    )

    with disposable_compose_project("dep-m1-neg", env_file, profiles=("ops",)) as project:
        for case_name in ("no_files", "traversal"):
            res = run_compose(
                env_file,
                [
                    "run",
                    "--rm",
                    "--no-deps",
                    "-e",
                    "BACKUP_AGE_IDENTITY=AGE-SECRET-KEY-1DUMMY",
                    "-v",
                    f"{bkp_root}:/backup:ro",
                    "backup",
                    "restaurar.sh",
                    f"/backup/{case_name}",
                ],
                project=project,
                profiles=("ops",),
                check=False,
                timeout=60,
            )
            assert res.returncode != 0, f"restaurar.sh deveria recusar caso {case_name}"


@pytest.mark.stack
def test_b6_b7_b12_qdrant_exige_api_key_e_postgres_recusa_admin_tcp_e_bancos_padrao(tmp_path: Path) -> None:
    """B6, B7, B12: Qdrant recusa sem api-key; Postgres recusa superusuário via TCP e app_user em postgres/template1."""
    ensure_api_image_built(tmp_path)
    env = sample_prod_env()
    env_file = write_env_file(tmp_path, env)

    with disposable_compose_project("dep-b6712", env_file) as project:
        up = run_compose(
            env_file,
            ["up", "-d", "--wait", "app-postgres", "qdrant"],
            project=project,
            check=False,
            timeout=180,
        )
        assert up.returncode == 0, f"Subida falhou:\n{up.stdout}\n{up.stderr}"

        probe_py = (
            "import os, urllib.request, urllib.error, psycopg\n"
            # B6: Qdrant recusa /collections sem api-key (401/403)
            "try:\n"
            "  urllib.request.urlopen('http://qdrant:6333/collections', timeout=10)\n"
            "  raise SystemExit('QDRANT_OPEN_WITHOUT_KEY')\n"
            "except urllib.error.HTTPError as e:\n"
            "  assert e.code in (401, 403), f'status inesperado sem chave: {e.code}'\n"
            # B6: Qdrant aceita com api-key
            "req = urllib.request.Request('http://qdrant:6333/collections', headers={'api-key': os.environ['QDRANT_API_KEY']})\n"
            "with urllib.request.urlopen(req, timeout=10) as r:\n"
            "  assert r.status == 200\n"
            # B7: superusuário recusado via TCP (pg_hba.conf)
            "try:\n"
            "  psycopg.connect(host='app-postgres', port=5432, dbname='postgres', user=os.environ['ADMIN_U'], password=os.environ['ADMIN_P'], connect_timeout=5)\n"
            "  raise SystemExit('SUPERUSER_ALLOWED_OVER_TCP')\n"
            "except psycopg.OperationalError as e:\n"
            "  assert 'pg_hba.conf' in str(e) or 'reject' in str(e).lower(), str(e)\n"
            # B12: papel de execução recusado nos bancos postgres e template1
            "for db in ('postgres', 'template1'):\n"
            "  try:\n"
            "    psycopg.connect(host='app-postgres', port=5432, dbname=db, user=os.environ['APP_U'], password=os.environ['APP_P'], connect_timeout=5)\n"
            "    raise SystemExit(f'APP_ALLOWED_ON_{db}')\n"
            "  except psycopg.OperationalError as e:\n"
            "    assert 'permission denied' in str(e).lower(), str(e)\n"
            "print('B6_B7_B12_PROBES_OK')"
        )

        probe = run_compose(
            env_file,
            [
                "run",
                "--rm",
                "--no-deps",
                "-e",
                f"QDRANT_API_KEY={env['QDRANT_API_KEY']}",
                "-e",
                f"ADMIN_U={env['APP_POSTGRES_ADMIN_USER']}",
                "-e",
                f"ADMIN_P={env['APP_POSTGRES_ADMIN_PASSWORD']}",
                "-e",
                f"APP_U={env['APP_POSTGRES_APP_USER']}",
                "-e",
                f"APP_P={env['APP_POSTGRES_APP_PASSWORD']}",
                "--entrypoint",
                "python",
                "migrate",
                "-c",
                probe_py,
            ],
            project=project,
            check=False,
            timeout=60,
        )
        assert probe.returncode == 0 and "B6_B7_B12_PROBES_OK" in probe.stdout, (
            f"Sonda B6/B7/B12 falhou:\nSTDOUT:\n{probe.stdout}\nSTDERR:\n{probe.stderr}"
        )
