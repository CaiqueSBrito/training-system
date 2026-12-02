"""Regressões N1 e N2 da reavaliação OpenAI R2 — pilha básica sem Langfuse e partida real do Redis endurecido."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess

import pytest

from conftest import (
    COMPOSE_PROD,
    INFRA_DIR,
    REPO_ROOT,
    disposable_compose_project,
    run_compose,
    sample_prod_env,
    write_env_file,
)

COMPOSE_LANGFUSE = INFRA_DIR / "compose.langfuse.yaml"

ALL_LANGFUSE_SECRETS = (
    "LANGFUSE_POSTGRES_PASSWORD",
    "LANGFUSE_SALT",
    "LANGFUSE_ENCRYPTION_KEY",
    "LANGFUSE_CLICKHOUSE_PASSWORD",
    "LANGFUSE_REDIS_AUTH",
    "LANGFUSE_MINIO_ROOT_PASSWORD",
    "LANGFUSE_NEXTAUTH_SECRET",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
)


def test_n1_pilha_basica_resolve_com_todas_variaveis_langfuse_vazias_e_overlay_recusa(tmp_path: Path) -> None:
    """N1: compose.prod.yaml sem perfil resolve com todos os LANGFUSE_* vazios/ausentes; overlay exige todos."""
    base_env = {k: v for k, v in sample_prod_env().items() if not k.startswith("LANGFUSE_")}
    # Inclui chaves LANGFUSE_* explicitamente vazias (igual ao .env.production.example sem Langfuse)
    for k in ALL_LANGFUSE_SECRETS:
        base_env[k] = ""
    env_file = write_env_file(tmp_path, base_env, name=".env.sem-langfuse")

    clean_proc_env = {k: v for k, v in os.environ.items() if not k.startswith("LANGFUSE_")}
    res = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_PROD), "--env-file", str(env_file), "config", "-q"],
        cwd=REPO_ROOT,
        env=clean_proc_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert res.returncode == 0, (
        f"compose.prod.yaml falhou sem Langfuse (N1):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    )

    # Com o overlay compose.langfuse.yaml ativo, cada segredo ausente/vazio deve ser recusado nomeando a variável
    for missing in ALL_LANGFUSE_SECRETS:
        env_ov = sample_prod_env(**{missing: ""})
        env_ov_file = write_env_file(tmp_path, env_ov, name=f".env.n1.{missing}")
        ov_res = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(COMPOSE_PROD),
                "-f",
                str(COMPOSE_LANGFUSE),
                "--env-file",
                str(env_ov_file),
                "--profile",
                "langfuse",
                "config",
                "-q",
            ],
            cwd=REPO_ROOT,
            env=clean_proc_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        combined = f"{ov_res.stdout}\n{ov_res.stderr}"
        assert ov_res.returncode != 0, f"Overlay compose.langfuse.yaml aceitou {missing} vazio"
        assert missing in combined, f"Erro do overlay não nomeou {missing}:\n{combined}"


@pytest.mark.stack
def test_n2_redis_endurecido_inicia_saudavel_le_conf_0600_e_exige_auth_sem_senha_em_ps(tmp_path: Path) -> None:
    """N2: Redis com read_only/cap_drop/no-new-privileges lê /tmp/redis.conf (0600, dono redis), responde PONG com auth e recusa sem auth."""
    env = sample_prod_env()
    redis_pass = env["LANGFUSE_REDIS_AUTH"]
    env_file = write_env_file(tmp_path, env)

    with disposable_compose_project(
        "dep-n2-redis",
        env_file,
        extra_files=(COMPOSE_LANGFUSE,),
        profiles=("langfuse",),
    ) as project:
        up = run_compose(
            env_file,
            ["up", "-d", "--wait", "redis"],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=120,
        )
        assert up.returncode == 0, f"Redis endurecido não ficou saudável (N2):\nSTDOUT:\n{up.stdout}\nSTDERR:\n{up.stderr}"

        # 1. PING autenticado funciona (usa REDISCLI_AUTH do ambiente)
        ping_ok = run_compose(
            env_file,
            ["exec", "-T", "redis", "redis-cli", "ping"],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=30,
        )
        assert ping_ok.returncode == 0 and "PONG" in ping_ok.stdout, f"PING autenticado falhou: {ping_ok.stdout} {ping_ok.stderr}"

        # 2. PING sem senha é recusado (NOAUTH)
        ping_noauth = run_compose(
            env_file,
            ["exec", "-T", "-e", "REDISCLI_AUTH=", "redis", "redis-cli", "ping"],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=30,
        )
        assert "NOAUTH" in f"{ping_noauth.stdout}\n{ping_noauth.stderr}", (
            f"Redis aceitou comando sem autenticação: {ping_noauth.stdout} {ping_noauth.stderr}"
        )

        # 3. /tmp/redis.conf pertence a redis com modo 600 e a senha não aparece em ps
        audit = run_compose(
            env_file,
            [
                "exec",
                "-T",
                "redis",
                "sh",
                "-eu",
                "-c",
                "stat -c '%U:%a' /tmp/redis.conf; ps -ef",
            ],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=30,
        )
        assert audit.returncode == 0, f"Auditoria do contêiner redis falhou: {audit.stderr}"
        lines = audit.stdout.splitlines()
        assert lines and lines[0].strip() == "redis:600", f"Permissão/dono inesperados em /tmp/redis.conf: {lines[:1]}"
        assert redis_pass not in audit.stdout, "Senha do Redis vazou na saída de ps"
        assert "--requirepass" not in audit.stdout, "--requirepass apareceu na linha de comando do Redis"


@pytest.mark.image_build
def test_worker_contem_opentelemetry_e_observabilidade_para_record_attempts(tmp_path: Path) -> None:
    """Regressão T-035/T-039: imagem worker inclui training-observability/opentelemetry exigido por training_llm.retry.record_attempts."""
    env_file = write_env_file(tmp_path, sample_prod_env())
    build = run_compose(env_file, ["build", "worker"], check=False, timeout=1200)
    assert build.returncode == 0, f"Build de worker falhou:\nSTDOUT:\n{build.stdout}\nSTDERR:\n{build.stderr}"

    probe = (
        "import opentelemetry.trace, training_observability; "
        "from training_llm.retry import record_attempts; "
        "record_attempts('embedding', 1); "
        "print('WORKER_OTEL_OK')"
    )
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:size=64m",
            "--entrypoint",
            "python",
            f"ghcr.io/caiquesbrito/training-system/worker:{sample_prod_env()['IMAGE_TAG']}",
            "-c",
            probe,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert proc.returncode == 0 and "WORKER_OTEL_OK" in proc.stdout, (
        f"Sonda opentelemetry no worker falhou:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
