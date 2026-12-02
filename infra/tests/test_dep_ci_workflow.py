"""Verificações de DEP-CI-001 — pipeline de integração contínua no GitHub Actions."""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
WEB_NPMRC = REPO_ROOT / "apps" / "web" / ".npmrc"

REQUIRED_APP_IMAGES = ("api", "worker", "web")
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
HARDCODED_SECRET_RE = re.compile(
    r"(AIza[0-9A-Za-z_-]{20,}"
    r"|sk-[0-9A-Za-z_-]{20,}"
    r"|sk-lf-[0-9A-Za-z_-]{10,}"
    r"|ghp_[0-9A-Za-z]{20,}"
    r"|gho_[0-9A-Za-z]{20,}"
    r"|github_pat_[0-9A-Za-z_]{20,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)


def _workflow_files() -> list[Path]:
    assert WORKFLOWS_DIR.is_dir(), (
        f"Diretório de workflows ausente: {WORKFLOWS_DIR.relative_to(REPO_ROOT)} (DEP-CI-001)"
    )
    files = sorted(
        p for p in WORKFLOWS_DIR.iterdir() if p.is_file() and p.suffix in {".yml", ".yaml"}
    )
    assert files, f"Nenhum arquivo YAML de workflow encontrado em {WORKFLOWS_DIR.relative_to(REPO_ROOT)}"
    return files


def _load_workflows() -> list[tuple[Path, dict[str, Any]]]:
    loaded: list[tuple[Path, dict[str, Any]]] = []
    for path in _workflow_files():
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"Workflow {path.name} não é um mapeamento YAML válido"
        loaded.append((path, data))
    return loaded


def _get_on_section(workflow: dict[str, Any]) -> Any:
    # PyYAML (YAML 1.1) interpreta a chave sem aspas `on:` como booleano True.
    if "on" in workflow:
        return workflow["on"]
    if True in workflow:
        return workflow[True]
    return None


def _all_jobs(workflows: list[tuple[Path, dict[str, Any]]]) -> list[tuple[Path, str, dict[str, Any]]]:
    result: list[tuple[Path, str, dict[str, Any]]] = []
    for path, wf in workflows:
        jobs = wf.get("jobs")
        assert isinstance(jobs, dict) and jobs, f"Workflow {path.name} não declara jobs"
        for job_id, job_cfg in jobs.items():
            assert isinstance(job_cfg, dict), f"Job {job_id!r} em {path.name} não é um mapeamento"
            result.append((path, str(job_id), job_cfg))
    return result


def _job_run_commands(job: dict[str, Any]) -> list[str]:
    commands: list[str] = []
    for step in job.get("steps", []) or []:
        if isinstance(step, dict) and isinstance(step.get("run"), str):
            commands.append(step["run"])
    return commands


def _job_uses_entries(job: dict[str, Any]) -> list[str]:
    entries: list[str] = []
    if isinstance(job.get("uses"), str):
        entries.append(job["uses"])
    for step in job.get("steps", []) or []:
        if isinstance(step, dict) and isinstance(step.get("uses"), str):
            entries.append(step["uses"])
    return entries


def _flatten_strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        out: list[str] = []
        for k, v in obj.items():
            out.extend(_flatten_strings(k))
            out.extend(_flatten_strings(v))
        return out
    if isinstance(obj, list):
        out = []
        for item in obj:
            out.extend(_flatten_strings(item))
        return out
    return []


def _job_text(job: dict[str, Any]) -> str:
    return "\n".join(_flatten_strings(job))


def _is_publish_job(job_id: str, job: dict[str, Any]) -> bool:
    text = _job_text(job).lower()
    if "ghcr.io" in text:
        return True
    for step in job.get("steps", []) or []:
        if not isinstance(step, dict):
            continue
        with_cfg = step.get("with") or {}
        if isinstance(with_cfg, dict) and with_cfg.get("push") is True:
            return True
        run_cmd = str(step.get("run") or "").lower()
        if "docker push" in run_cmd or "--push" in run_cmd:
            return True
    return "publish" in job_id.lower() or "publicar" in job_id.lower()


def _is_docker_build_job(job_id: str, job: dict[str, Any]) -> bool:
    for step in job.get("steps", []) or []:
        if not isinstance(step, dict):
            continue
        uses = str(step.get("uses") or "")
        if "docker/build-push-action" in uses:
            return True
        run_cmd = str(step.get("run") or "")
        if re.search(r"\bdocker\s+(buildx\s+)?build\b", run_cmd):
            return True
    return False


def _job_needs(job: dict[str, Any]) -> set[str]:
    raw = job.get("needs")
    if raw is None:
        return set()
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, list):
        return {str(item) for item in raw}
    return set()


def _transitive_needs(job_id: str, jobs_map: dict[str, dict[str, Any]]) -> set[str]:
    visited: set[str] = set()
    stack = list(_job_needs(jobs_map[job_id]))
    while stack:
        dep = stack.pop()
        if dep in visited:
            continue
        visited.add(dep)
        if dep in jobs_map:
            stack.extend(_job_needs(jobs_map[dep]))
    return visited


def _is_web_job(job: dict[str, Any]) -> bool:
    defaults = job.get("defaults") or {}
    defaults_run = defaults.get("run") or {} if isinstance(defaults, dict) else {}
    defaults_wd = str(defaults_run.get("working-directory") or "") if isinstance(defaults_run, dict) else ""
    if "apps/web" in defaults_wd:
        return True
    for step in job.get("steps", []) or []:
        if not isinstance(step, dict):
            continue
        if "apps/web" in str(step.get("working-directory") or ""):
            return True
        if "apps/web" in str(step.get("run") or ""):
            return True
    return False


def _is_validator_job(job: dict[str, Any]) -> bool:
    return any("validar-governanca" in cmd for cmd in _job_run_commands(job))


def _is_python_test_job(job: dict[str, Any]) -> bool:
    cmds = "\n".join(_job_run_commands(job))
    return "pytest" in cmds and isinstance(job.get("services"), dict)


def test_workflow_existe_e_e_valido() -> None:
    """DEP-CI-001: existe ao menos um workflow YAML válido em .github/workflows/."""
    workflows = _load_workflows()
    for path, wf in workflows:
        assert wf.get("name"), f"Workflow {path.name} deve definir `name`"
        assert _get_on_section(wf) is not None, f"Workflow {path.name} deve definir gatilho `on`"
        jobs = wf.get("jobs")
        assert isinstance(jobs, dict) and jobs, f"Workflow {path.name} deve definir `jobs`"

    actionlint = shutil.which("actionlint")
    if actionlint:
        files = [str(p) for p, _ in workflows]
        proc = subprocess.run(
            [actionlint, *files],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"actionlint reportou erros nos workflows:\n{proc.stdout}\n{proc.stderr}"
        )


def test_workflow_dispara_em_push_e_pull_request_para_main() -> None:
    """DEP-CI-001: workflow dispara em todo push e todo pull_request (sem filtro de branch)."""
    workflows = _load_workflows()
    matched = False
    for _, wf in workflows:
        on_cfg = _get_on_section(wf)
        if isinstance(on_cfg, list):
            if "push" in on_cfg and "pull_request" in on_cfg:
                matched = True
                break
            continue
        if not isinstance(on_cfg, dict):
            continue
        if "push" not in on_cfg or "pull_request" not in on_cfg:
            continue
        push_cfg = on_cfg["push"]
        pr_cfg = on_cfg["pull_request"]
        push_has_branch_filter = isinstance(push_cfg, dict) and bool(
            push_cfg.get("branches") or push_cfg.get("branches-ignore")
        )
        pr_has_branch_filter = isinstance(pr_cfg, dict) and bool(
            pr_cfg.get("branches") or pr_cfg.get("branches-ignore")
        )
        if not push_has_branch_filter and not pr_has_branch_filter:
            matched = True
            break

    assert matched, (
        "Nenhum workflow em .github/workflows/ dispara em todo `push` e todo `pull_request` sem filtro de branch"
    )


def test_workflow_configura_concurrency() -> None:
    """DEP-CI-001: workflow configura `concurrency` com `group` e `cancel-in-progress`."""
    workflows = _load_workflows()
    for path, wf in workflows:
        conc = wf.get("concurrency")
        assert isinstance(conc, dict), f"Workflow {path.name} deve configurar bloco `concurrency`"
        assert isinstance(conc.get("group"), str) and conc["group"].strip(), (
            f"Workflow {path.name} deve definir `concurrency.group` não vazio"
        )
        assert "cancel-in-progress" in conc, (
            f"Workflow {path.name} deve definir `concurrency.cancel-in-progress`"
        )


def test_job_validador_governanca() -> None:
    """DEP-CI-001: existe job que executa `uv run validar-governanca`."""
    jobs = _all_jobs(_load_workflows())
    validator_jobs = [
        (path, job_id, job) for path, job_id, job in jobs if _is_validator_job(job)
    ]
    assert validator_jobs, "Nenhum job executa `validar-governanca`"
    for path, job_id, job in validator_jobs:
        cmds = "\n".join(_job_run_commands(job))
        assert re.search(r"\buv\s+run\b[^\n]*\bvalidar-governanca\b", cmds), (
            f"Job {job_id!r} em {path.name} deve invocar `uv run ... validar-governanca`"
        )


def test_job_pytest_com_servicos_postgres_17_e_qdrant() -> None:
    """DEP-CI-001: job Python roda `uv sync --all-packages --frozen` e `uv run pytest` com Postgres 17 e Qdrant."""
    jobs = _all_jobs(_load_workflows())
    py_jobs = [(path, job_id, job) for path, job_id, job in jobs if _is_python_test_job(job)]
    assert py_jobs, "Nenhum job de testes Python com serviços `postgres` e `qdrant` encontrado"

    path, job_id, job = py_jobs[0]
    services = job.get("services") or {}
    assert isinstance(services, dict) and services, (
        f"Job {job_id!r} em {path.name} deve declarar `services`"
    )

    pg_images = [
        str(cfg.get("image") or "")
        for cfg in services.values()
        if isinstance(cfg, dict) and "postgres" in str(cfg.get("image") or "").lower()
    ]
    qdrant_images = [
        str(cfg.get("image") or "")
        for cfg in services.values()
        if isinstance(cfg, dict) and "qdrant" in str(cfg.get("image") or "").lower()
    ]
    assert pg_images, f"Job {job_id!r} em {path.name} não declara serviço Postgres"
    assert qdrant_images, f"Job {job_id!r} em {path.name} não declara serviço Qdrant"

    for img in pg_images:
        assert re.search(r"postgres:17(\.\d+)?", img), (
            f"Serviço Postgres em {job_id!r} deve usar Postgres 17 fixado, encontrado: {img!r}"
        )
        assert not img.endswith(":latest"), f"Imagem Postgres não pode usar :latest: {img!r}"

    for img in qdrant_images:
        assert re.search(r"qdrant/qdrant:v\d+\.\d+", img), (
            f"Serviço Qdrant em {job_id!r} deve usar versão fixada, encontrado: {img!r}"
        )
        assert not img.endswith(":latest"), f"Imagem Qdrant não pode usar :latest: {img!r}"

    cmds = "\n".join(_job_run_commands(job))
    assert re.search(r"\buv\s+sync\b[^\n]*--all-packages", cmds) and "--frozen" in cmds, (
        f"Job {job_id!r} deve sincronizar dependências com `uv sync --all-packages --frozen`"
    )
    assert re.search(r"\buv\s+run\b[^\n]*\bpytest\b", cmds), (
        f"Job {job_id!r} deve executar testes com `uv run ... pytest`"
    )


def test_job_web_lint_test_build_com_npm_ci_e_carencia() -> None:
    """DEP-CI-001: job da web executa npm ci (com carência ADR-0007), lint, typecheck, testes e build."""
    assert WEB_NPMRC.is_file(), f"Arquivo de carência npm ausente: {WEB_NPMRC.relative_to(REPO_ROOT)}"
    npmrc_text = WEB_NPMRC.read_text(encoding="utf-8")
    assert re.search(r"^\s*before\s*=\s*\d{4}-\d{2}-\d{2}\s*$", npmrc_text, flags=re.MULTILINE), (
        "apps/web/.npmrc deve fixar carência com `before=AAAA-MM-DD` (ADR-0007)"
    )

    jobs = _all_jobs(_load_workflows())
    web_jobs = [(path, job_id, job) for path, job_id, job in jobs if _is_web_job(job)]
    assert web_jobs, "Nenhum job encontrado para `apps/web`"

    combined_cmds = "\n".join(
        cmd for _, _, job in web_jobs for cmd in _job_run_commands(job)
    )
    assert re.search(r"\bnpm\s+ci\b", combined_cmds), "Job da web deve instalar com `npm ci`"
    assert not re.search(r"\bnpm\s+install\b", combined_cmds), (
        "Job da web não deve usar `npm install`; use `npm ci`"
    )
    assert re.search(r"\bnpm\s+run\s+lint\b", combined_cmds), "Job da web deve rodar `npm run lint`"
    assert re.search(r"\bnpm\s+run\s+typecheck\b", combined_cmds), (
        "Job da web deve rodar `npm run typecheck`"
    )
    assert re.search(r"\b(npm\s+(run\s+)?test|npx\s+vitest\s+run)\b", combined_cmds), (
        "Job da web deve rodar os testes (vitest / npm test)"
    )
    assert re.search(r"\bnpm\s+run\s+build\b", combined_cmds), "Job da web deve rodar `npm run build`"


def test_jobs_constroem_as_tres_imagens_das_apps() -> None:
    """DEP-CI-001: CI constrói as imagens Docker de api, worker e web em push e pull_request (sem push)."""
    jobs = _all_jobs(_load_workflows())
    build_jobs = [
        (path, job_id, job)
        for path, job_id, job in jobs
        if _is_docker_build_job(job_id, job) and not _is_publish_job(job_id, job)
    ]
    assert build_jobs, "Nenhum job de build de imagens Docker (sem publicação) encontrado para push/PR"

    build_blob = "\n".join(f"{job_id}\n{_job_text(job)}" for _, job_id, job in build_jobs)
    for app in REQUIRED_APP_IMAGES:
        has_app_ref = (
            f"apps/{app}/Dockerfile" in build_blob
            or re.search(rf"(^|[\s'\",/\[])({app})([\s'\",/\]:]|$)", build_blob) is not None
        )
        assert has_app_ref, f"Build Docker no CI não cobre a imagem `{app}`"


def test_publicacao_ghcr_so_em_push_para_main_apos_verificacoes() -> None:
    """DEP-CI-001: publicação no GHCR só roda em push para main, com SHA do commit e após os checks."""
    workflows = _load_workflows()
    publish_entries: list[tuple[Path, str, dict[str, Any], dict[str, dict[str, Any]]]] = []
    for path, wf in workflows:
        jobs_map = wf.get("jobs") or {}
        for job_id, job_cfg in jobs_map.items():
            if _is_publish_job(str(job_id), job_cfg):
                publish_entries.append((path, str(job_id), job_cfg, jobs_map))

    assert publish_entries, "Nenhum job de publicação no GHCR encontrado"

    for path, job_id, job, jobs_map in publish_entries:
        cond = str(job.get("if") or "")
        assert "github.event_name == 'push'" in cond or 'github.event_name == "push"' in cond, (
            f"Job de publicação {job_id!r} em {path.name} deve restringir `if` a `github.event_name == 'push'`"
        )
        assert (
            "github.ref == 'refs/heads/main'" in cond
            or 'github.ref == "refs/heads/main"' in cond
            or "github.ref_name == 'main'" in cond
            or 'github.ref_name == "main"' in cond
        ), (
            f"Job de publicação {job_id!r} em {path.name} deve restringir `if` à branch `main`"
        )

        text = _job_text(job)
        assert "ghcr.io" in text.lower(), (
            f"Job de publicação {job_id!r} em {path.name} deve publicar em `ghcr.io`"
        )
        assert "github.sha" in text, (
            f"Job de publicação {job_id!r} em {path.name} deve etiquetar imagens com `github.sha`"
        )

        for app in REQUIRED_APP_IMAGES:
            assert re.search(rf"(^|[\s'\",/\[])({app})([\s'\",/\]:]|$)", text), (
                f"Publicação no GHCR ({job_id!r}) não cobre a imagem `{app}`"
            )

        deps = _transitive_needs(job_id, jobs_map)
        assert deps, f"Job de publicação {job_id!r} deve declarar `needs:` dos jobs de verificação"
        validator_ids = {jid for jid, jcfg in jobs_map.items() if _is_validator_job(jcfg)}
        pytest_ids = {jid for jid, jcfg in jobs_map.items() if _is_python_test_job(jcfg)}
        web_ids = {jid for jid, jcfg in jobs_map.items() if _is_web_job(jcfg)}

        assert deps & validator_ids, (
            f"Job de publicação {job_id!r} deve depender do job de validação da governança"
        )
        assert deps & pytest_ids, (
            f"Job de publicação {job_id!r} deve depender do job de testes Python"
        )
        assert deps & web_ids, (
            f"Job de publicação {job_id!r} deve depender do job de lint/test/build da web"
        )


def test_todas_actions_fixadas_por_sha_40_caracteres() -> None:
    """DEP-CI-001: todas as actions em `uses:` são fixadas por SHA hexadecimal de 40 caracteres."""
    jobs = _all_jobs(_load_workflows())
    checked = 0
    for path, job_id, job in jobs:
        for uses in _job_uses_entries(job):
            if uses.startswith("./"):
                continue
            if uses.startswith("docker://"):
                assert "@sha256:" in uses, (
                    f"Referência docker:// em {path.name}:{job_id} deve ser fixada por digest: {uses!r}"
                )
                checked += 1
                continue
            assert "@" in uses, f"Action sem referência de versão em {path.name}:{job_id}: {uses!r}"
            _, ref = uses.rsplit("@", 1)
            assert SHA40_RE.match(ref), (
                f"Action em {path.name}:{job_id} não está fixada por SHA de 40 caracteres: {uses!r}"
            )
            checked += 1
    assert checked > 0, "Nenhuma GitHub Action encontrada nos workflows"


def test_permissions_minimas_por_job() -> None:
    """DEP-CI-001: permissions mínimas por job (`contents: read`; `packages: write` só na publicação)."""
    workflows = _load_workflows()
    for path, wf in workflows:
        top_perms = wf.get("permissions")
        if top_perms is not None:
            assert isinstance(top_perms, dict), (
                f"`permissions` no topo de {path.name} não pode ser string ampla (ex.: write-all): {top_perms!r}"
            )
            for scope, level in top_perms.items():
                assert level != "write", (
                    f"`permissions` no topo de {path.name} não pode conceder escrita ({scope}: write)"
                )

    jobs = _all_jobs(workflows)
    publish_count = 0
    for path, job_id, job in jobs:
        perms = job.get("permissions")
        assert isinstance(perms, dict) and perms, (
            f"Job {job_id!r} em {path.name} deve declarar `permissions:` explícito"
        )
        assert perms.get("contents") == "read", (
            f"Job {job_id!r} em {path.name} deve declarar `contents: read`, encontrado: {perms!r}"
        )

        if _is_publish_job(job_id, job):
            publish_count += 1
            assert perms.get("packages") == "write", (
                f"Job de publicação {job_id!r} em {path.name} deve declarar `packages: write`"
            )
            extra_writes = {
                scope
                for scope, level in perms.items()
                if level == "write" and scope != "packages"
            }
            assert not extra_writes, (
                f"Job de publicação {job_id!r} em {path.name} tem permissões de escrita extras: {extra_writes}"
            )
        else:
            write_scopes = {scope for scope, level in perms.items() if level == "write"}
            assert not write_scopes, (
                f"Job não-publicador {job_id!r} em {path.name} não pode ter permissão de escrita: {write_scopes}"
            )

    assert publish_count >= 1, "Esperado ao menos um job de publicação com `packages: write`"


def test_workflows_sem_segredos_em_claro_nem_chaves_llm() -> None:
    """DEP-CI-001 / DEP-SEG-001: workflows não contêm segredos em claro nem chaves de provedores de LLM."""
    for path in _workflow_files():
        raw = path.read_text(encoding="utf-8")
        assert not HARDCODED_SECRET_RE.search(raw), (
            f"Possível segredo em claro detectado em {path.relative_to(REPO_ROOT)}"
        )
        for forbidden_llm_secret in ("GEMINI_API_KEY", "OPENROUTER_API_KEY"):
            assert forbidden_llm_secret not in raw, (
                f"Segredo de provedor LLM ({forbidden_llm_secret}) não deve entrar no CI ({path.name})"
            )
