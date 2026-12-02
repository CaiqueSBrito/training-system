"""Verificações R4 (T-033 R3-01 e T-034): estágio models congelado do uv.lock com hashes e isolamento de ambiente."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess

import pytest

from conftest import (
    API_DOCKERFILE,
    BACKUP_SCRIPT,
    INFRA_DIR,
    REPO_ROOT,
    RESTORE_SCRIPT,
    WORKER_DOCKERFILE,
    require_compose_prod,
    run_compose,
    sample_prod_env,
    write_env_file,
)

RESTORE_HOST_SCRIPT = INFRA_DIR / "backup" / "restaurar-host.sh"

MODELS_EXPORTS: dict[str, tuple[Path, list[str]]] = {
    "api": (
        REPO_ROOT / "apps" / "api" / "models-requirements.txt",
        [
            "uv",
            "export",
            "--frozen",
            "--no-dev",
            "--no-emit-project",
            "--no-emit-workspace",
            "--no-header",
            "--package",
            "training-retrieval",
            "--prune",
            "training-ingestion",
            "--prune",
            "training-observability",
            "--prune",
            "training-lineage",
            "--prune",
            "training-contracts",
            "--prune",
            "torch",
            "--prune",
            "torchvision",
            "--prune",
            "transformers",
            "--prune",
            "scipy",
            "--prune",
            "scikit-learn",
            "--format",
            "requirements.txt",
        ],
    ),
    "worker": (
        REPO_ROOT / "apps" / "worker" / "models-requirements.txt",
        [
            "uv",
            "export",
            "--frozen",
            "--no-dev",
            "--no-emit-project",
            "--no-emit-workspace",
            "--no-header",
            "--package",
            "training-ingestion",
            "--prune",
            "training-llm",
            "--prune",
            "training-lineage",
            "--prune",
            "training-contracts",
            "--prune",
            "qdrant-client",
            "--format",
            "requirements.txt",
        ],
    ),
}


@pytest.mark.parametrize("service", ["api", "worker"])
def test_models_requirements_corresponde_exatamente_ao_export_do_uv_lock(service: str) -> None:
    """R3-01: apps/{api,worker}/models-requirements.txt deve coincidir exatamente com uv export --frozen do uv.lock."""
    req_path, cmd = MODELS_EXPORTS[service]
    assert req_path.is_file(), f"Arquivo congelado ausente: {req_path.relative_to(REPO_ROOT)}"

    proc = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert proc.returncode == 0, f"`{' '.join(cmd)}` falhou (exit {proc.returncode}):\n{proc.stderr}"

    expected = proc.stdout
    actual = req_path.read_text(encoding="utf-8")
    assert actual == expected, (
        f"{req_path.relative_to(REPO_ROOT)} divergiu do export atual do uv.lock; "
        f"regenere com: {' '.join(cmd)} -o {req_path.relative_to(REPO_ROOT)}"
    )
    assert "--hash=sha256:" in actual, f"{req_path.relative_to(REPO_ROOT)} não contém hashes SHA-256"


@pytest.mark.parametrize(
    ("service", "dockerfile"),
    [("api", API_DOCKERFILE), ("worker", WORKER_DOCKERFILE)],
)
def test_estagio_models_instala_com_require_hashes_no_deps_sem_unsafe_best_match(
    service: str,
    dockerfile: Path,
) -> None:
    """R3-01: estágio models usa --require-hashes --no-deps -r, sem unsafe-best-match e sem copiar código/uv.lock."""
    content = dockerfile.read_text(encoding="utf-8")
    assert "unsafe-best-match" not in content, f"{dockerfile.name} não pode usar --index-strategy unsafe-best-match"

    match = re.search(
        r"FROM\s+\S+\s+AS\s+models\b(?P<body>.*?)^FROM\s+",
        content,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match is not None, f"Estágio `AS models` não encontrado em {dockerfile}"
    stage_body = match.group("body")

    assert f"COPY apps/{service}/models-requirements.txt /tmp/models-requirements.txt" in stage_body
    assert "--require-hashes" in stage_body
    assert "--no-deps" in stage_body
    assert "-r /tmp/models-requirements.txt" in stage_body
    assert "COPY packages" not in stage_body
    assert "uv.lock" not in stage_body
    assert "pyproject.toml" not in stage_body


@pytest.mark.parametrize(
    "secret_var",
    ["QDRANT_API_KEY", "API_ATTEMPT_KEY_SECRET", "API_CSRF_SECRET"],
)
def test_run_compose_isola_segredos_herdados_do_ambiente_do_processo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    secret_var: str,
) -> None:
    """T-034: variáveis obrigatórias no ambiente do processo (como no CI) não vazam para run_compose."""
    require_compose_prod()
    monkeypatch.setenv(secret_var, "valor-sintetico-herdado-do-ci-nao-deve-vazar")

    env = sample_prod_env(**{secret_var: None})
    env_file = write_env_file(tmp_path, env, name=f".env.ci-isolated.{secret_var}")

    result = run_compose(env_file, ["config"], check=False, timeout=60)
    combined = f"{result.stdout}\n{result.stderr}"
    assert result.returncode != 0, (
        f"run_compose herdou {secret_var} do processo e aceitou ausência no --env-file"
    )
    assert secret_var in combined, f"Erro não nomeou {secret_var}:\n{combined}"
    assert "valor-sintetico-herdado-do-ci-nao-deve-vazar" not in combined


def test_restaurar_host_nao_passa_pgpassword_em_argv_e_falha_fechado_na_remocao_de_volumes() -> None:
    """N-B1 e N-B2: restaurar-host.sh exporta PGPASSWORD sem valor em argv e falha fechado na remoção de volumes."""
    content = RESTORE_HOST_SCRIPT.read_text(encoding="utf-8")
    non_comment_lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    non_comment = "\n".join(non_comment_lines)

    # N-B1: nunca passar PGPASSWORD=<valor> na linha de comando do docker compose
    assert not re.search(r"-e\s+['\"]?PGPASSWORD=", non_comment), (
        "restaurar-host.sh não pode passar PGPASSWORD=<valor> na linha de comando"
    )
    assert re.search(r"\bexport\s+PGPASSWORD=", non_comment), (
        "restaurar-host.sh deve exportar PGPASSWORD no ambiente antes do compose run"
    )
    assert re.search(r"-e\s+PGPASSWORD\b(?!=)", non_comment), (
        "restaurar-host.sh deve repassar -e PGPASSWORD sem valor na linha de comando"
    )

    # N-B2: nunca ignorar erro de docker volume rm com || true; conferir com docker volume inspect que sumiu
    assert not re.search(r"docker\s+volume\s+rm[^\n]*\|\|\s*true", non_comment), (
        "restaurar-host.sh não pode usar `docker volume rm ... || true`"
    )
    assert "docker volume inspect" in non_comment, (
        "restaurar-host.sh deve conferir com `docker volume inspect` antes do `compose up`"
    )


@pytest.mark.parametrize("script_path", [BACKUP_SCRIPT, RESTORE_SCRIPT])
def test_scripts_backup_validam_colecao_com_arroba_percent_encode_e_recusam_invalidas(
    script_path: Path,
) -> None:
    """R4 (T-035): aceita coleções com '@' (embedding_key), codifica com jq @uri na URL e recusa ../x, a/b e espaços."""
    content = script_path.read_text(encoding="utf-8")
    assert "@uri" in content, f"{script_path.name} deve percent-encodar o nome da coleção na URL do Qdrant via jq @uri"

    fn_match = re.search(
        r"validate_collection_name\(\)\s*\{.*?\n\}",
        content,
        flags=re.DOTALL,
    )
    assert fn_match is not None, f"Função validate_collection_name ausente em {script_path.name}"
    fn_def = fn_match.group(0)

    def _run_validator(name: str) -> int:
        proc = subprocess.run(
            ["sh", "-c", f'{fn_def}\nvalidate_collection_name "$1"', "sh", name],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        return proc.returncode

    assert _run_validator("gemini-embedding-2@3072@fmt-v1") == 0
    assert _run_validator("bkp_probe") == 0
    for bad in ("../x", "a/b", "nome com espaco", "a..b", "-comeca-hifen", ".oculta", ""):
        assert _run_validator(bad) != 0, f"{script_path.name} aceitou coleção inválida: {bad!r}"
