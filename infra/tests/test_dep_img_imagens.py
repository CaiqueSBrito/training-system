"""Verificações de DEP-IMG-001 — imagens das apps (não root, sem segredos/testes, reranker offline)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess

import pytest

from conftest import (
    API_DOCKERFILE,
    REPO_ROOT,
    WEB_DOCKERFILE,
    WORKER_DOCKERFILE,
    require_compose_prod,
    resolve_compose_config,
    run_compose,
    sample_prod_env,
    write_env_file,
)


def _extract_from_lines(dockerfile: Path) -> list[str]:
    return [
        line.strip()
        for line in dockerfile.read_text(encoding="utf-8").splitlines()
        if re.match(r"^FROM\s+", line.strip(), flags=re.IGNORECASE)
    ]


@pytest.mark.parametrize(
    ("service", "dockerfile"),
    [
        ("api", API_DOCKERFILE),
        ("worker", WORKER_DOCKERFILE),
        ("web", WEB_DOCKERFILE),
    ],
)
def test_dockerfiles_existem_multi_stage_com_digest_e_usuario_nao_root(
    service: str, dockerfile: Path
) -> None:
    """DEP-IMG-001: Dockerfiles multi-stage, bases fixadas por digest (@sha256) e USER não root."""
    assert dockerfile.is_file(), f"Dockerfile ausente: {dockerfile.relative_to(REPO_ROOT)}"
    content = dockerfile.read_text(encoding="utf-8")
    from_lines = _extract_from_lines(dockerfile)
    assert len(from_lines) >= 2, f"{service} deve usar build multi-stage (>= 2 instruções FROM)"

    stage_names: set[str] = set()
    for line in from_lines:
        tokens = line.split()
        # Ignora flags como --platform=...
        idx = 1
        while idx < len(tokens) and tokens[idx].startswith("--"):
            idx += 1
        image_ref = tokens[idx]
        if "AS" in [t.upper() for t in tokens[idx + 1 :]]:
            as_pos = [t.upper() for t in tokens].index("AS")
            stage_names.add(tokens[as_pos + 1])
        if image_ref in stage_names:
            continue
        assert "@sha256:" in image_ref, f"Imagem base em {dockerfile.name} não fixada por digest: {image_ref}"
        assert not image_ref.endswith(":latest"), f"Tag :latest proibida em {dockerfile.name}"

    user_lines = [
        line.strip()
        for line in content.splitlines()
        if re.match(r"^USER\s+", line.strip(), flags=re.IGNORECASE)
    ]
    assert user_lines, f"{dockerfile.name} não define instrução USER não root"
    final_user = user_lines[-1].split()[1].lower()
    assert final_user not in {"root", "0", "0:0"}, f"Usuário final de {service} é root: {final_user}"


def test_dockerfiles_python_configuram_modo_offline_e_revisao_reranker() -> None:
    """DEP-IMG-001: api/worker definem HF_HUB_OFFLINE=1 e TRANSFORMERS_OFFLINE=1; api fixa revisão do reranker."""
    from training_retrieval.reranker import REVISION

    for dockerfile in (API_DOCKERFILE, WORKER_DOCKERFILE):
        assert dockerfile.is_file(), f"Dockerfile ausente: {dockerfile.relative_to(REPO_ROOT)}"
        text = dockerfile.read_text(encoding="utf-8")
        assert "HF_HUB_OFFLINE=1" in text or "HF_HUB_OFFLINE 1" in text, (
            f"{dockerfile.name} deve definir HF_HUB_OFFLINE=1"
        )
        assert "TRANSFORMERS_OFFLINE=1" in text or "TRANSFORMERS_OFFLINE 1" in text, (
            f"{dockerfile.name} deve definir TRANSFORMERS_OFFLINE=1"
        )

    api_text = API_DOCKERFILE.read_text(encoding="utf-8")
    assert REVISION in api_text or "training_retrieval.reranker" in api_text, (
        f"apps/api/Dockerfile deve baixar o reranker na revisão fixada ({REVISION})"
    )


@pytest.mark.image_build
@pytest.mark.parametrize("service", ["api", "worker", "web"])
def test_imagem_construida_nao_roda_como_root_nem_contem_segredos_ou_testes(
    tmp_path: Path, service: str
) -> None:
    """DEP-IMG-001 (cenário 1): imagem construída roda sem root, sem .env/segredos, sem testes e sem ferramentas de build."""
    require_compose_prod()
    env_file = write_env_file(tmp_path, sample_prod_env())

    build = run_compose(env_file, ["build", service], check=False, timeout=1200)
    assert build.returncode == 0, f"Build de {service} falhou:\nSTDOUT:\n{build.stdout}\nSTDERR:\n{build.stderr}"

    resolved = resolve_compose_config(tmp_path)
    image = str(resolved["services"][service]["image"])

    inspect_proc = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    info = json.loads(inspect_proc.stdout)[0]
    cfg = info["Config"]

    user = str(cfg.get("User") or "").strip().lower()
    assert user and user not in {"root", "0", "0:0"}, f"Imagem {service} configurada como root: {user!r}"

    env_list = cfg.get("Env") or []
    for forbidden_env in ("GEMINI_API_KEY=", "OPENROUTER_API_KEY=", "API_ATTEMPT_KEY_SECRET=", "API_CSRF_SECRET=", "APP_POSTGRES_PASSWORD="):
        assert not any(e.startswith(forbidden_env) and e.split("=", 1)[1] for e in env_list), (
            f"Imagem {service} contém segredo em Config.Env ({forbidden_env})"
        )

    uid_proc = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "id", image, "-u"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert int(uid_proc.stdout.strip()) != 0, f"Processo em {service} rodou com UID 0"

    audit_script = (
        "set -eu; "
        "for p in /app/.env /app/.env.production /app/.env.local /app/.git /app/governanca /app/evals; do "
        "  if [ -e \"$p\" ]; then echo \"FORBIDDEN:$p\"; exit 1; fi; "
        "done; "
        "if find /app -maxdepth 4 \\( -name '.env' -o -name '.env.production' -o -name 'test_*.py' -o -name '*.test.ts' -o -name '*.test.tsx' \\) | grep -q .; then "
        "  echo 'FORBIDDEN:env_or_tests_found'; exit 1; "
        "fi; "
        "for tool in gcc g++ make uv; do "
        "  if command -v \"$tool\" >/dev/null 2>&1; then echo \"FORBIDDEN_TOOL:$tool\"; exit 1; fi; "
        "done"
    )
    audit_proc = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--entrypoint", "sh", image, "-c", audit_script],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert audit_proc.returncode == 0, (
        f"Auditoria da camada final de {service} encontrou artefato proibido:\n"
        f"STDOUT:\n{audit_proc.stdout}\nSTDERR:\n{audit_proc.stderr}"
    )


@pytest.mark.image_build
def test_imagem_api_carrega_reranker_sem_rede_externa(tmp_path: Path) -> None:
    """DEP-IMG-001 (cenário 2): imagem da api iniciada com --network none carrega os pesos fixados do reranker."""
    require_compose_prod()
    env_file = write_env_file(tmp_path, sample_prod_env())

    build = run_compose(env_file, ["build", "api"], check=False, timeout=1200)
    assert build.returncode == 0, f"Build de api falhou:\nSTDOUT:\n{build.stdout}\nSTDERR:\n{build.stderr}"

    resolved = resolve_compose_config(tmp_path)
    image = str(resolved["services"]["api"]["image"])

    probe = (
        "import math; "
        "from types import SimpleNamespace; "
        "from training_retrieval.reranker import LocalReranker; "
        "r = LocalReranker('/app/packages/retrieval/calibration/bge-v1.json'); "
        "scores = r.score(['Qual é a função da membrana celular?'], "
        "[SimpleNamespace(text='A membrana celular delimita a célula e controla trocas.')]); "
        "assert len(scores) == 1 and math.isfinite(scores[0]) and 0.0 <= scores[0] <= 1.0; "
        "print(f'RERANKER_OFFLINE_OK:{scores[0]:.4f}')"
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
            image,
            "-c",
            probe,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert proc.returncode == 0, (
        f"Reranker offline falhou na imagem api (exit {proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    assert "RERANKER_OFFLINE_OK:" in proc.stdout
