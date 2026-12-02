"""Verificações de DEP-OBS-001 — subida saudável e provisionamento declarativo do Langfuse em produção (T-041)."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

import pytest
import yaml

from conftest import (
    COMPOSE_PROD,
    ENV_PROD_EXAMPLE,
    INFRA_DIR,
    REPO_ROOT,
    disposable_compose_project,
    parse_memory_bytes,
    resolve_compose_config,
    run_compose,
    sample_prod_env,
    write_env_file,
)

COMPOSE_LANGFUSE = INFRA_DIR / "compose.langfuse.yaml"

LANGFUSE_INIT_REQUIRED_VARS = (
    "LANGFUSE_INIT_ORG_ID",
    "LANGFUSE_INIT_ORG_NAME",
    "LANGFUSE_INIT_PROJECT_ID",
    "LANGFUSE_INIT_PROJECT_NAME",
    "LANGFUSE_INIT_USER_EMAIL",
    "LANGFUSE_INIT_USER_NAME",
    "LANGFUSE_INIT_USER_PASSWORD",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
)

LANGFUSE_SERVICES = (
    "langfuse-postgres",
    "clickhouse",
    "redis",
    "minio",
    "langfuse-worker",
    "langfuse-web",
)

BASIC_CONTINUOUS_SERVICES = (
    "app-postgres",
    "qdrant",
    "api",
    "worker",
    "web",
    "caddy",
)


def _sample_langfuse_init_env(**overrides: str | None) -> dict[str, str]:
    """Ambiente sintético completo com todas as variáveis LANGFUSE_INIT_* preenchidas."""
    env = sample_prod_env()
    env.setdefault("LANGFUSE_INIT_ORG_ID", "ts-prod-org-synthetic")
    env.setdefault("LANGFUSE_INIT_ORG_NAME", "Training System Test Org")
    env.setdefault("LANGFUSE_INIT_PROJECT_ID", "ts-prod-proj-synthetic")
    env.setdefault("LANGFUSE_INIT_PROJECT_NAME", "Training System Test Project")
    env.setdefault("LANGFUSE_INIT_USER_EMAIL", "admin@example.invalid")
    env.setdefault("LANGFUSE_INIT_USER_NAME", "Admin Synthetic")
    env.setdefault("LANGFUSE_INIT_USER_PASSWORD", "Synthet1c-Init-Pass-2026!")
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def _parse_max_old_space_size_mb(node_options: str) -> int | None:
    match = re.search(r"--max-old-space-size=(\d+)", node_options)
    return int(match.group(1)) if match else None


def _service_mem_bytes(service_cfg: dict) -> int:
    assert "mem_limit" in service_cfg and service_cfg["mem_limit"] is not None
    return parse_memory_bytes(service_cfg["mem_limit"])


def test_overlay_langfuse_exige_todas_variaveis_init_e_mapeia_em_langfuse_web(tmp_path: Path) -> None:
    """DEP-OBS-001: compose config com overlay exige todos os segredos/campos LANGFUSE_INIT_* e preserva pilha básica sem eles."""
    # 1. Pilha básica (sem overlay) continua resolvendo sem LANGFUSE_INIT_*
    base_env = {k: v for k, v in _sample_langfuse_init_env().items() if not k.startswith("LANGFUSE_")}
    for var in LANGFUSE_INIT_REQUIRED_VARS:
        base_env[var] = ""
    base_env_file = write_env_file(tmp_path, base_env, name=".env.base-sem-langfuse")
    base_res = run_compose(base_env_file, ["config", "-q"], check=False, timeout=60)
    assert base_res.returncode == 0, (
        f"compose.prod.yaml sem overlay falhou com LANGFUSE_INIT_* vazias:\n{base_res.stdout}\n{base_res.stderr}"
    )

    # 2. Com o overlay ativo, cada variável LANGFUSE_INIT_* ausente ou vazia deve falhar nomeando a variável
    for missing in LANGFUSE_INIT_REQUIRED_VARS:
        for variant_name, value in (("ausente", None), ("vazia", "")):
            env = _sample_langfuse_init_env(**{missing: value})
            env_file = write_env_file(tmp_path, env, name=f".env.{missing}.{variant_name}")
            res = run_compose(
                env_file,
                ["config", "-q"],
                extra_files=(COMPOSE_LANGFUSE,),
                profiles=("langfuse",),
                check=False,
                timeout=60,
            )
            combined = f"{res.stdout}\n{res.stderr}"
            assert res.returncode != 0, (
                f"compose.langfuse.yaml aceitou {missing} {variant_name} no perfil langfuse"
            )
            assert missing in combined, (
                f"Erro do compose não nomeou {missing} ({variant_name}):\n{combined}"
            )
            # Nenhum outro segredo pode vazar na saída de erro
            for secret_var in ("LANGFUSE_INIT_USER_PASSWORD", "LANGFUSE_SECRET_KEY", "LANGFUSE_NEXTAUTH_SECRET"):
                if secret_var != missing and env.get(secret_var):
                    assert env[secret_var] not in combined, f"Segredo {secret_var} vazou no erro do compose"

    # 3. Com todas preenchidas, langfuse-web recebe o mapeamento declarativo completo
    full_env = _sample_langfuse_init_env()
    full_env_file = write_env_file(tmp_path, full_env, name=".env.full-langfuse")
    res_ok = run_compose(
        full_env_file,
        ["config"],
        extra_files=(COMPOSE_LANGFUSE,),
        profiles=("langfuse",),
        check=False,
        timeout=60,
    )
    assert res_ok.returncode == 0, f"compose config com overlay falhou:\n{res_ok.stdout}\n{res_ok.stderr}"
    merged = yaml.safe_load(res_ok.stdout)
    web_env = merged["services"]["langfuse-web"]["environment"]

    assert web_env.get("LANGFUSE_INIT_ORG_ID") == full_env["LANGFUSE_INIT_ORG_ID"]
    assert web_env.get("LANGFUSE_INIT_ORG_NAME") == full_env["LANGFUSE_INIT_ORG_NAME"]
    assert web_env.get("LANGFUSE_INIT_PROJECT_ID") == full_env["LANGFUSE_INIT_PROJECT_ID"]
    assert web_env.get("LANGFUSE_INIT_PROJECT_NAME") == full_env["LANGFUSE_INIT_PROJECT_NAME"]
    assert web_env.get("LANGFUSE_INIT_PROJECT_PUBLIC_KEY") == full_env["LANGFUSE_PUBLIC_KEY"]
    assert web_env.get("LANGFUSE_INIT_PROJECT_SECRET_KEY") == full_env["LANGFUSE_SECRET_KEY"]
    assert web_env.get("LANGFUSE_INIT_USER_EMAIL") == full_env["LANGFUSE_INIT_USER_EMAIL"]
    assert web_env.get("LANGFUSE_INIT_USER_NAME") == full_env["LANGFUSE_INIT_USER_NAME"]
    assert web_env.get("LANGFUSE_INIT_USER_PASSWORD") == full_env["LANGFUSE_INIT_USER_PASSWORD"]

    # 4. .env.production.example documenta todas as variáveis de init sem senha preenchida
    example_entries: dict[str, str] = {}
    for raw_line in ENV_PROD_EXAMPLE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        k, _, v = line.partition("=")
        example_entries[k.strip()] = v.strip()

    for var in LANGFUSE_INIT_REQUIRED_VARS:
        assert var in example_entries, f"Variável {var} ausente em .env.production.example"
    assert example_entries["LANGFUSE_INIT_USER_PASSWORD"] == "", (
        "LANGFUSE_INIT_USER_PASSWORD deve ficar vazia em .env.production.example"
    )


def test_limites_memoria_e_node_options_langfuse_coerentes_com_medido_e_adr0019(tmp_path: Path) -> None:
    """DEP-OBS-001: limites de memória e --max-old-space-size coerentes com o medido (~726 MiB ocioso) e VM de 32 GiB."""
    env_file = write_env_file(tmp_path, _sample_langfuse_init_env(), name=".env.mem-langfuse")
    res = run_compose(
        env_file,
        ["config"],
        extra_files=(COMPOSE_LANGFUSE,),
        profiles=("langfuse",),
        check=False,
        timeout=60,
    )
    assert res.returncode == 0, f"compose config falhou:\n{res.stdout}\n{res.stderr}"
    merged = yaml.safe_load(res.stdout)
    services = merged["services"]

    # langfuse-web: acima dos ~726 MiB ociosos e do heap OOM de 503 MB; NODE_OPTIONS coerente abaixo do mem_limit
    web_mem_mib = _service_mem_bytes(services["langfuse-web"]) // (1024**2)
    web_node_opts = str((services["langfuse-web"].get("environment") or {}).get("NODE_OPTIONS", ""))
    web_heap_mb = _parse_max_old_space_size_mb(web_node_opts)
    assert web_mem_mib >= 2048, f"langfuse-web mem_limit muito baixo ({web_mem_mib} MiB < 2048 MiB)"
    assert web_heap_mb is not None, f"langfuse-web precisa de NODE_OPTIONS com --max-old-space-size: {web_node_opts!r}"
    assert 1024 <= web_heap_mb < web_mem_mib, (
        f"langfuse-web --max-old-space-size={web_heap_mb} deve ficar entre 1024 e mem_limit ({web_mem_mib} MiB)"
    )

    # langfuse-worker: acima dos ~429 MiB ociosos com margem sob carga e NODE_OPTIONS abaixo do mem_limit
    worker_mem_mib = _service_mem_bytes(services["langfuse-worker"]) // (1024**2)
    worker_node_opts = str((services["langfuse-worker"].get("environment") or {}).get("NODE_OPTIONS", ""))
    worker_heap_mb = _parse_max_old_space_size_mb(worker_node_opts)
    assert worker_mem_mib >= 2048, f"langfuse-worker mem_limit muito baixo ({worker_mem_mib} MiB < 2048 MiB)"
    assert worker_heap_mb is not None, (
        f"langfuse-worker precisa de NODE_OPTIONS com --max-old-space-size: {worker_node_opts!r}"
    )
    assert 1024 <= worker_heap_mb < worker_mem_mib, (
        f"langfuse-worker --max-old-space-size={worker_heap_mb} deve ficar entre 1024 e mem_limit ({worker_mem_mib} MiB)"
    )

    # Soma dos serviços contínuos (básica + perfil langfuse) cabe na VM de 32 GiB com margem >= 4 GiB para SO/cache
    total_bytes = sum(
        _service_mem_bytes(services[svc])
        for svc in (*BASIC_CONTINUOUS_SERVICES, *LANGFUSE_SERVICES)
    )
    total_gib = total_bytes / (1024**3)
    assert total_gib <= 28.0, (
        f"Soma dos limites contínuos ({total_gib:.2f} GiB) excede o orçamento seguro de 28 GiB na VM de 32 GiB"
    )


@pytest.mark.stack
def test_perfil_langfuse_sobe_saudavel_sem_reinicio_e_provisiona_declarativamente(tmp_path: Path) -> None:
    """DEP-OBS-001: perfil langfuse sobe com up -d --wait saudável (RestartCount 0) e provisiona org, projeto, chaves e usuário."""
    pub_key = f"pk-lf-{secrets.token_hex(12)}"
    sec_key = f"sk-lf-{secrets.token_hex(16)}"
    org_id = f"ts-org-{secrets.token_hex(6)}"
    org_name = "Training System Declarative Org"
    proj_id = f"ts-proj-{secrets.token_hex(6)}"
    proj_name = "Training System Declarative Project"
    user_email = f"admin-{secrets.token_hex(4)}@example.invalid"
    user_name = "Admin Declarative"
    user_pass = f"Init-{secrets.token_hex(12)}-A1!"

    env = _sample_langfuse_init_env(
        LANGFUSE_PUBLIC_KEY=pub_key,
        LANGFUSE_SECRET_KEY=sec_key,
        LANGFUSE_NEXTAUTH_SECRET=secrets.token_hex(32),
        LANGFUSE_SALT=secrets.token_hex(32),
        LANGFUSE_ENCRYPTION_KEY=secrets.token_hex(32),
        LANGFUSE_POSTGRES_PASSWORD=secrets.token_hex(16),
        LANGFUSE_CLICKHOUSE_PASSWORD=secrets.token_hex(16),
        LANGFUSE_REDIS_AUTH=secrets.token_hex(16),
        LANGFUSE_MINIO_ROOT_PASSWORD=secrets.token_hex(16),
        LANGFUSE_INIT_ORG_ID=org_id,
        LANGFUSE_INIT_ORG_NAME=org_name,
        LANGFUSE_INIT_PROJECT_ID=proj_id,
        LANGFUSE_INIT_PROJECT_NAME=proj_name,
        LANGFUSE_INIT_USER_EMAIL=user_email,
        LANGFUSE_INIT_USER_NAME=user_name,
        LANGFUSE_INIT_USER_PASSWORD=user_pass,
    )
    env_file = write_env_file(tmp_path, env, name=".env.stack-langfuse")

    with disposable_compose_project(
        "dep-obs-lf",
        env_file,
        extra_files=(COMPOSE_LANGFUSE,),
        profiles=("langfuse",),
    ) as project:
        up = run_compose(
            env_file,
            ["up", "-d", "--wait", "langfuse-web", "langfuse-worker"],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=300,
        )
        assert up.returncode == 0, (
            f"Perfil langfuse falhou em `up -d --wait` (exit {up.returncode}):\n"
            f"STDOUT:\n{up.stdout}\nSTDERR:\n{up.stderr}"
        )

        # 1. Conferir estado, healthcheck, RestartCount == 0 e OOMKilled == False nos 6 serviços
        for svc in LANGFUSE_SERVICES:
            cid_res = run_compose(
                env_file,
                ["ps", "-q", svc],
                project=project,
                extra_files=(COMPOSE_LANGFUSE,),
                profiles=("langfuse",),
                check=False,
                timeout=30,
            )
            cid = cid_res.stdout.strip()
            assert cid, f"Contêiner não encontrado para serviço {svc}"

            insp = subprocess.run(
                ["docker", "inspect", cid],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            data = json.loads(insp.stdout)[0]
            state = data["State"]
            health = (state.get("Health") or {}).get("Status")
            assert state.get("Status") == "running", f"{svc} não está running: {state}"
            assert health == "healthy", f"{svc} não está healthy: {state}"
            assert data.get("RestartCount") == 0, f"{svc} reiniciou (RestartCount={data.get('RestartCount')})"
            assert state.get("OOMKilled") is False, f"{svc} sofreu OOMKilled"

        # 2. Conferir provisionamento declarativo de projeto e chaves via API pública autenticada do Langfuse
        auth_b64 = base64.b64encode(f"{pub_key}:{sec_key}".encode("utf-8")).decode("ascii")
        probe_js = (
            "const host = process.env.HOSTNAME || '127.0.0.1';"
            "const h = { Authorization: 'Basic ' + process.env.LF_AUTH_B64 };"
            "fetch(`http://${host}:3000/api/public/projects`, { headers: h })"
            ".then(async r => {"
            "  const body = await r.text();"
            "  console.log(JSON.stringify({ status: r.status, body }));"
            "  process.exit(r.status === 200 ? 0 : 1);"
            "})"
            ".catch(err => { console.error(err); process.exit(1); });"
        )
        api_probe = run_compose(
            env_file,
            ["exec", "-T", "-e", f"LF_AUTH_B64={auth_b64}", "langfuse-web", "node", "-e", probe_js],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=30,
        )
        assert api_probe.returncode == 0, (
            f"Consulta autenticada GET /api/public/projects falhou:\n"
            f"STDOUT:\n{api_probe.stdout}\nSTDERR:\n{api_probe.stderr}"
        )
        probe_payload = json.loads(api_probe.stdout.strip().splitlines()[-1])
        assert probe_payload["status"] == 200
        projects_doc = json.loads(probe_payload["body"])
        projects = projects_doc.get("data") or []
        matching = [p for p in projects if p.get("id") == proj_id]
        assert matching, f"Projeto {proj_id} não encontrado na resposta de /api/public/projects: {projects_doc}"
        assert matching[0].get("name") == proj_name

        # 3. Conferir organização e usuário inicial no Postgres do Langfuse
        sql = (
            "SELECT o.id, o.name, u.email "
            "FROM organizations o "
            "JOIN organization_memberships m ON m.org_id = o.id "
            "JOIN users u ON u.id = m.user_id "
            f"WHERE o.id = '{org_id}' AND u.email = '{user_email}';"
        )
        pg_check = run_compose(
            env_file,
            [
                "exec",
                "-T",
                "langfuse-postgres",
                "psql",
                "-U",
                env["LANGFUSE_POSTGRES_USER"],
                "-d",
                env["LANGFUSE_POSTGRES_DB"],
                "-tAc",
                sql,
            ],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=30,
        )
        assert pg_check.returncode == 0, f"Consulta ao langfuse-postgres falhou: {pg_check.stderr}"
        row = pg_check.stdout.strip()
        assert row == f"{org_id}|{org_name}|{user_email}", (
            f"Organização/usuário inicial não provisionados como esperado: {row!r}"
        )
