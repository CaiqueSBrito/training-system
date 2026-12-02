"""Verificações de DEP-SEG-001 — segredos fora do repositório e validação de ambiente."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from conftest import (
    COMPOSE_PROD,
    DOCKERIGNORE_ROOT,
    ENV_PROD_EXAMPLE,
    REPO_ROOT,
    REQUIRED_SECRETS,
    require_compose_prod,
    resolve_compose_config,
    run_compose,
    sample_prod_env,
    write_env_file,
)


def _parse_env_example(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        assert sep == "=", f"Linha inválida em {path.name}: {raw_line!r}"
        entries[key.strip()] = value.strip()
    return entries


def test_env_production_example_existe_sem_valores_de_segredo() -> None:
    """DEP-SEG-001: .env.production.example versionado, completo e sem valores de segredo."""
    assert ENV_PROD_EXAMPLE.is_file(), f"Arquivo ausente: {ENV_PROD_EXAMPLE.relative_to(REPO_ROOT)}"
    entries = _parse_env_example(ENV_PROD_EXAMPLE)

    expected_empty_secrets = (
        *REQUIRED_SECRETS,
        "LANGFUSE_SECRET_KEY",
    )
    for var in expected_empty_secrets:
        assert var in entries, f"Variável de segredo ausente em .env.production.example: {var}"
        assert entries[var] == "", f"Segredo {var} não pode ter valor preenchido em .env.production.example"

    expected_documented = (
        "IMAGE_TAG",
        "SITE_ADDRESS",
        "ACME_EMAIL",
        "APP_POSTGRES_DB",
        "APP_POSTGRES_ADMIN_USER",
        "APP_POSTGRES_MIGRATOR_USER",
        "APP_POSTGRES_APP_USER",
        "PROMPT_SOURCE",
        "API_COOKIE_SECURE",
        "API_DOCS_ENABLED",
        "API_PASSWORD_HASH_CONCURRENCY",
        "WORKER_CONCURRENCY",
        "WORKER_MEMORY_BYTES",
    )
    for var in expected_documented:
        assert var in entries, f"Variável de produção ausente em .env.production.example: {var}"

    assert entries["API_COOKIE_SECURE"].lower() == "true"
    assert entries["API_DOCS_ENABLED"].lower() == "false"
    assert entries["PROMPT_SOURCE"] == "offline"

    content = ENV_PROD_EXAMPLE.read_text(encoding="utf-8")
    assert not re.search(r"(AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{20,}|sk-lf-[0-9A-Za-z_-]{10,})", content), (
        ".env.production.example parece conter chave real"
    )


@pytest.mark.parametrize("missing_var", REQUIRED_SECRETS)
def test_compose_recusa_segredo_obrigatorio_ausente(tmp_path: Path, missing_var: str) -> None:
    """DEP-SEG-001: subir/validar sem segredo obrigatório falha nomeando a variável, sem vazar outros segredos."""
    require_compose_prod()
    env = sample_prod_env(**{missing_var: None})
    env_file = write_env_file(tmp_path, env, name=f".env.missing.{missing_var}")

    result = run_compose(env_file, ["config"], check=False, timeout=60)
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode != 0, f"compose.prod.yaml aceitou ausência de {missing_var}"
    assert missing_var in combined, f"Erro não nomeou a variável ausente {missing_var}:\n{combined}"

    for secret_name in REQUIRED_SECRETS:
        if secret_name == missing_var:
            continue
        secret_val = env[secret_name]
        assert secret_val not in combined, f"Valor de {secret_name} vazou na saída de erro"


def test_compose_isola_segredos_por_servico_sem_env_file(tmp_path: Path) -> None:
    """DEP-SEG-001: cada serviço recebe apenas suas variáveis explícitas, sem env_file amplo."""
    require_compose_prod()
    raw = yaml.safe_load(COMPOSE_PROD.read_text(encoding="utf-8"))
    for svc_name, svc in raw.get("services", {}).items():
        assert "env_file" not in svc, f"Serviço {svc_name} usa env_file amplo em vez de environment explícito"

    resolved = resolve_compose_config(tmp_path)
    services = resolved["services"]

    def env_keys(service_name: str) -> set[str]:
        env_map = services[service_name].get("environment") or {}
        return set(env_map.keys())

    forbidden_for_edge = {
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "API_ATTEMPT_KEY_SECRET",
        "API_CSRF_SECRET",
        "APP_POSTGRES_PASSWORD",
        "APP_POSTGRES_ADMIN_PASSWORD",
        "APP_POSTGRES_MIGRATOR_PASSWORD",
        "APP_POSTGRES_APP_PASSWORD",
        "POSTGRES_PASSWORD",
        "LANGFUSE_SECRET_KEY",
    }
    assert env_keys("web").isdisjoint(forbidden_for_edge), f"web recebeu segredo indevido: {env_keys('web') & forbidden_for_edge}"
    assert env_keys("caddy").isdisjoint(forbidden_for_edge), f"caddy recebeu segredo indevido: {env_keys('caddy') & forbidden_for_edge}"

    forbidden_for_runtime_apps = {
        "POSTGRES_PASSWORD",
        "APP_POSTGRES_ADMIN_PASSWORD",
        "APP_POSTGRES_MIGRATOR_PASSWORD",
    }
    assert env_keys("api").isdisjoint(forbidden_for_runtime_apps)
    assert env_keys("worker").isdisjoint(forbidden_for_runtime_apps)

    forbidden_for_migrate = {
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "API_ATTEMPT_KEY_SECRET",
        "API_CSRF_SECRET",
        "APP_POSTGRES_ADMIN_PASSWORD",
        "APP_POSTGRES_APP_PASSWORD",
    }
    assert env_keys("migrate").isdisjoint(forbidden_for_migrate)

    # API e worker devem receber a senha do papel de execução (não admin nem migrador)
    sample = sample_prod_env()
    assert services["api"]["environment"]["APP_POSTGRES_PASSWORD"] == sample["APP_POSTGRES_APP_PASSWORD"]
    assert services["worker"]["environment"]["APP_POSTGRES_PASSWORD"] == sample["APP_POSTGRES_APP_PASSWORD"]
    assert services["migrate"]["environment"]["APP_POSTGRES_PASSWORD"] == sample["APP_POSTGRES_MIGRATOR_PASSWORD"]


def test_api_fixa_cookie_secure_true_e_recusa_false(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """DEP-SEG-001: produção fixa API_COOKIE_SECURE=true e API_DOCS_ENABLED=false; ApiSettings recusa false."""
    resolved = resolve_compose_config(tmp_path)
    api_env = resolved["services"]["api"]["environment"]
    assert str(api_env.get("API_COOKIE_SECURE", "")).lower() == "true"
    assert str(api_env.get("API_DOCS_ENABLED", "")).lower() == "false"

    from training_api.config import ApiSettings

    bad_env = sample_prod_env(API_COOKIE_SECURE="false")
    env_file = write_env_file(tmp_path, bad_env, name=".env.insecure")
    monkeypatch.setenv("APP_POSTGRES_DB", bad_env["APP_POSTGRES_DB"])
    monkeypatch.setenv("APP_POSTGRES_USER", bad_env["APP_POSTGRES_APP_USER"])
    monkeypatch.setenv("APP_POSTGRES_PASSWORD", bad_env["APP_POSTGRES_APP_PASSWORD"])
    monkeypatch.setenv("API_ATTEMPT_KEY_SECRET", bad_env["API_ATTEMPT_KEY_SECRET"])
    monkeypatch.setenv("API_CSRF_SECRET", bad_env["API_CSRF_SECRET"])
    monkeypatch.setenv("API_COOKIE_SECURE", "false")
    with pytest.raises(ValueError, match="cookie_secure|Secure"):
        ApiSettings.from_env(env_file)


def test_dockerignore_bloqueia_env_e_artefatos_sensiveis() -> None:
    """DEP-SEG-001 / DEP-IMG-001: .dockerignore exclui .env, .git, .venv, governanca, evals e testes."""
    assert DOCKERIGNORE_ROOT.is_file(), f"Arquivo ausente: {DOCKERIGNORE_ROOT.relative_to(REPO_ROOT)}"
    lines = [
        line.strip()
        for line in DOCKERIGNORE_ROOT.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    joined = "\n".join(lines)
    for pattern in (".env", ".git", ".venv", "node_modules", "governanca", "evals"):
        assert pattern in joined, f".dockerignore não exclui {pattern!r}"
