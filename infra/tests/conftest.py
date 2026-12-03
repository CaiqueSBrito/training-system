"""Fixtures e utilitários compartilhados das verificações de produção (T-033)."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
from typing import Any, Iterator
from uuid import uuid4

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
INFRA_DIR = REPO_ROOT / "infra"
COMPOSE_PROD = INFRA_DIR / "compose.prod.yaml"
COMPOSE_DEV = INFRA_DIR / "compose.dev.yaml"
CADDYFILE = INFRA_DIR / "Caddyfile"
ENV_PROD_EXAMPLE = REPO_ROOT / ".env.production.example"
DOCKERIGNORE_ROOT = REPO_ROOT / ".dockerignore"

API_DOCKERFILE = REPO_ROOT / "apps" / "api" / "Dockerfile"
WORKER_DOCKERFILE = REPO_ROOT / "apps" / "worker" / "Dockerfile"
WEB_DOCKERFILE = REPO_ROOT / "apps" / "web" / "Dockerfile"

POSTGRES_INITDB_SCRIPT = INFRA_DIR / "postgres" / "initdb" / "10-papeis.sh"
POSTGRES_GRANTS_SQL = INFRA_DIR / "postgres" / "grants.sql"
MIGRATE_SCRIPT = INFRA_DIR / "migrate" / "migrar.py"
BACKUP_SCRIPT = INFRA_DIR / "backup" / "backup.sh"
RESTORE_SCRIPT = INFRA_DIR / "backup" / "restaurar.sh"

REQUIRED_SECRETS = (
    "APP_POSTGRES_ADMIN_PASSWORD",
    "APP_POSTGRES_MIGRATOR_PASSWORD",
    "APP_POSTGRES_APP_PASSWORD",
    "APP_POSTGRES_BACKUP_PASSWORD",
    "QDRANT_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "API_ATTEMPT_KEY_SECRET",
    "API_CSRF_SECRET",
)

TEST_IMAGE_TAG = os.environ.get("T033_IMAGE_TAG", "t033-local-test")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "stack: sobe pilha descartável no Docker Compose")
    config.addinivalue_line("markers", "image_build: constrói e inspeciona imagens Docker das apps")


def sample_prod_env(**overrides: str | None) -> dict[str, str]:
    """Ambiente sintético completo para validação do compose.prod.yaml (sem segredos reais)."""
    env: dict[str, str] = {
        "IMAGE_TAG": TEST_IMAGE_TAG,
        "API_IMAGE_DIGEST": "sha256:" + "1" * 64,
        "WORKER_IMAGE_DIGEST": "sha256:" + "2" * 64,
        "WEB_IMAGE_DIGEST": "sha256:" + "3" * 64,
        "BACKUP_IMAGE_DIGEST": "sha256:" + "4" * 64,
        "SITE_ADDRESS": "localhost",
        "ACME_EMAIL": "operacao@example.invalid",
        "CADDY_TLS": "internal",
        "APP_POSTGRES_DB": "training_system_test",
        "APP_POSTGRES_ADMIN_USER": "training_admin",
        "APP_POSTGRES_ADMIN_PASSWORD": "test-admin-pass-synthetic-01",
        "APP_POSTGRES_MIGRATOR_USER": "training_migrator",
        "APP_POSTGRES_MIGRATOR_PASSWORD": "test-migrator-pass-synthetic-02",
        "APP_POSTGRES_APP_USER": "training_app",
        "APP_POSTGRES_APP_PASSWORD": "test-app-pass-synthetic-03",
        "APP_POSTGRES_BACKUP_USER": "training_backup",
        "APP_POSTGRES_BACKUP_PASSWORD": "test-backup-pass-synthetic-08",
        "QDRANT_API_KEY": "test-qdrant-api-key-synthetic-09",
        "BACKUP_AGE_RECIPIENT": "age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p",
        "GEMINI_API_KEY": "test-gemini-key-synthetic-04",
        "OPENROUTER_API_KEY": "test-openrouter-key-synthetic-05",
        "GENERATION_MODEL": "gemini-3.1-flash-lite",
        "INPUT_JUDGE_MODEL": "gemini/gemini-3.1-flash-lite",
        "OUTPUT_JUDGE_MODEL": "openrouter/anthropic/claude-haiku-5.5",
        "INGESTION_JUDGE_MODEL": "gemini/gemini-3.1-flash-lite",
        "EMBEDDING_MODEL": "gemini-embedding-2",
        "EMBEDDING_DIM": "3072",
        "EMBEDDING_FORMAT_VERSION": "fmt-v1",
        "RERANKER_MODEL": "BAAI/bge-reranker-v2-m3",
        "PROMPT_SOURCE": "offline",
        "LLM_TIMEOUT_SECONDS": "60",
        "CHAT_MAX_INPUT_CHARS": "4000",
        "CHAT_MAX_ITEMS": "10",
        "API_ATTEMPT_KEY_SECRET": "test-attempt-secret-synthetic-06",
        "API_CSRF_SECRET": "test-csrf-secret-synthetic-07-32bytes",
        "API_COOKIE_SECURE": "true",
        "API_DOCS_ENABLED": "false",
        "API_PASSWORD_HASH_CONCURRENCY": "2",
        "API_CHAT_TURN_TIMEOUT_SECONDS": "180",
        "WORKER_CONCURRENCY": "1",
        "WORKER_DOCX_MAX_ENTRADAS": "1000",
        "WORKER_DOCX_MAX_TOTAL_BYTES": "134217728",
        "WORKER_DOCX_MAX_RAZAO": "100",
        "WORKER_MEMORY_BYTES": "4294967296",
        "WORKER_CPU_SECONDS": "300",
        "WORKER_FILE_BYTES": "20971520",
        "WORKER_WALL_SECONDS": "600",
        "WORKER_DOCUMENT_TIMEOUT": "300",
        "WORKER_MAX_NUM_PAGES": "1000",
        "WORKER_MAX_FILE_SIZE": "20971520",
        "BACKUP_HOST_DIR": "/tmp/training-system-backups-test",
        # Variáveis do perfil opcional langfuse (usadas apenas com --profile langfuse)
        "LANGFUSE_HOST": "http://localhost:3000",
        "LANGFUSE_PUBLIC_KEY": "pk-lf-synthetic-test",
        "LANGFUSE_SECRET_KEY": "sk-lf-synthetic-test",
        "LANGFUSE_NEXTAUTH_SECRET": "test-lf-nextauth-synthetic",
        "LANGFUSE_SALT": "test-lf-salt-synthetic",
        "LANGFUSE_ENCRYPTION_KEY": "0" * 64,
        "LANGFUSE_INIT_ORG_ID": "ts-org-synthetic-test",
        "LANGFUSE_INIT_ORG_NAME": "Training System Synthetic",
        "LANGFUSE_INIT_PROJECT_ID": "ts-proj-synthetic-test",
        "LANGFUSE_INIT_PROJECT_NAME": "Training System Project Synthetic",
        "LANGFUSE_INIT_USER_EMAIL": "admin-synthetic@example.invalid",
        "LANGFUSE_INIT_USER_NAME": "Admin Synthetic",
        "LANGFUSE_INIT_USER_PASSWORD": "Test-Lf-Init-Pass-Synthetic-2026!",
        "LANGFUSE_POSTGRES_DB": "langfuse",
        "LANGFUSE_POSTGRES_USER": "langfuse",
        "LANGFUSE_POSTGRES_PASSWORD": "test-lf-pg-synthetic",
        "LANGFUSE_CLICKHOUSE_DB": "default",
        "LANGFUSE_CLICKHOUSE_USER": "clickhouse",
        "LANGFUSE_CLICKHOUSE_PASSWORD": "test-lf-ch-synthetic",
        "LANGFUSE_REDIS_AUTH": "test-lf-redis-synthetic",
        "LANGFUSE_MINIO_ROOT_USER": "minio",
        "LANGFUSE_MINIO_ROOT_PASSWORD": "test-lf-minio-synthetic",
    }
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def write_env_file(directory: Path, env: dict[str, str], name: str = ".env.prod.test") -> Path:
    path = directory / name
    lines = [f"{key}={value}" for key, value in env.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def require_compose_prod() -> Path:
    assert COMPOSE_PROD.is_file(), f"Arquivo ausente: {COMPOSE_PROD.relative_to(REPO_ROOT)}"
    return COMPOSE_PROD


def run_compose(
    env_file: Path,
    args: list[str],
    *,
    project: str | None = None,
    extra_files: tuple[Path, ...] = (),
    profiles: tuple[str, ...] = (),
    check: bool = True,
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    require_compose_prod()
    cmd = ["docker", "compose"]
    if project:
        cmd.extend(["-p", project])
    cmd.extend(["-f", str(COMPOSE_PROD)])
    for extra in extra_files:
        cmd.extend(["-f", str(extra)])
    cmd.extend(["--env-file", str(env_file)])
    for profile in profiles:
        cmd.extend(["--profile", profile])
    cmd.extend(args)
    managed_keys = set(sample_prod_env().keys()) | set(REQUIRED_SECRETS)
    sub_env = {
        key: value
        for key, value in os.environ.items()
        if key not in managed_keys and not key.startswith("LANGFUSE_")
    }
    return subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        env=sub_env,
        capture_output=True,
        text=True,
        check=check,
        timeout=timeout,
    )


def resolve_compose_config(
    tmp_path: Path,
    *,
    env_overrides: dict[str, str | None] | None = None,
    profiles: tuple[str, ...] = (),
) -> dict[str, Any]:
    env = sample_prod_env(**(env_overrides or {}))
    env_file = write_env_file(tmp_path, env)
    result = run_compose(env_file, ["config"], profiles=profiles, check=False, timeout=60)
    assert result.returncode == 0, (
        f"`docker compose config` falhou (exit {result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
    parsed = yaml.safe_load(result.stdout)
    assert isinstance(parsed, dict), "Saída do `docker compose config` não é um mapeamento YAML"
    return parsed


def disposable_project_name(prefix: str) -> str:
    return f"ts-t033-{prefix}-{uuid4().hex[:8]}"


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def disposable_compose_project(
    prefix: str,
    env_file: Path,
    *,
    extra_files: tuple[Path, ...] = (),
    profiles: tuple[str, ...] = (),
) -> Iterator[str]:
    """Garante teardown completo (`down -v --remove-orphans`) do projeto descartável."""
    project = disposable_project_name(prefix)
    try:
        yield project
    finally:
        if COMPOSE_PROD.is_file():
            run_compose(
                env_file,
                ["down", "-v", "--remove-orphans"],
                project=project,
                extra_files=extra_files,
                profiles=profiles,
                check=False,
                timeout=120,
            )


def ensure_api_image_built(tmp_path: Path) -> str:
    """Constrói a imagem da api (também usada pelo migrate) com etiqueta de teste."""
    require_compose_prod()
    assert API_DOCKERFILE.is_file(), f"Arquivo ausente: {API_DOCKERFILE.relative_to(REPO_ROOT)}"
    env_file = write_env_file(tmp_path, sample_prod_env(), name=".env.build.api")
    result = run_compose(env_file, ["build", "api"], extra_files=(COMPOSE_DEV,), check=False, timeout=900)
    assert result.returncode == 0, (
        f"Build da imagem api falhou (exit {result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
    config = resolve_compose_config(tmp_path)
    return str(config["services"]["api"]["image"])


def parse_memory_bytes(value: Any) -> int:
    """Converte mem_limit do `docker compose config` (int em bytes ou string com sufixo) para bytes."""
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    units = {
        "b": 1,
        "k": 1024,
        "kb": 1024,
        "ki": 1024,
        "kib": 1024,
        "m": 1024**2,
        "mb": 1024**2,
        "mi": 1024**2,
        "mib": 1024**2,
        "g": 1024**3,
        "gb": 1024**3,
        "gi": 1024**3,
        "gib": 1024**3,
    }
    for suffix in sorted(units, key=len, reverse=True):
        if text.endswith(suffix):
            return int(float(text[: -len(suffix)]) * units[suffix])
    return int(text)


def parse_duration_seconds(value: Any) -> float:
    """Converte durações do compose (ex.: '240s', '4m0s', '10m0s') para segundos."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().lower()
    total = 0.0
    num = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch.isdigit() or ch == ".":
            num += ch
            i += 1
        else:
            unit = ""
            while i < len(text) and text[i].isalpha():
                unit += text[i]
                i += 1
            factor = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}[unit]
            total += float(num) * factor
            num = ""
    if num:
        total += float(num)
    return total
