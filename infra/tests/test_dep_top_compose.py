"""Verificações de DEP-TOP-001 — topologia de produção, limites, healthchecks e subida ordenada."""

from __future__ import annotations

import json
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
import training_lineage
import yaml

from conftest import (
    disposable_compose_project,
    ensure_api_image_built,
    parse_duration_seconds,
    parse_memory_bytes,
    resolve_compose_config,
    run_compose,
    sample_prod_env,
    write_env_file,
)


def _alembic_code_head() -> str:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(training_lineage.__file__).with_name("migrations")))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None
    return str(head)


def _service_mem_limit_bytes(service_cfg: dict) -> int | None:
    if "mem_limit" in service_cfg and service_cfg["mem_limit"] is not None:
        return parse_memory_bytes(service_cfg["mem_limit"])
    deploy_mem = (
        service_cfg.get("deploy", {})
        .get("resources", {})
        .get("limits", {})
        .get("memory")
    )
    if deploy_mem is not None:
        return parse_memory_bytes(deploy_mem)
    return None


def test_compose_prod_config_valido_e_servicos_obrigatorios(tmp_path: Path) -> None:
    """DEP-TOP-001: compose.prod.yaml resolve sem erros e declara os serviços da ADR-0019."""
    resolved = resolve_compose_config(tmp_path)
    services = set(resolved.get("services", {}).keys())
    required = {"app-postgres", "qdrant", "migrate", "api", "worker", "web", "caddy"}
    assert required.issubset(services), f"Serviços ausentes: {required - services}"

    with_ops = resolve_compose_config(tmp_path, profiles=("ops",))
    assert "backup" in with_ops["services"], "Serviço backup ausente no perfil ops"

    with_langfuse = resolve_compose_config(tmp_path, profiles=("langfuse",))
    assert "langfuse-web" in with_langfuse["services"], "Perfil langfuse ausente em compose.prod.yaml"


def test_apenas_caddy_publica_portas_80_e_443(tmp_path: Path) -> None:
    """DEP-TOP-001 / DEP-PRX-001: somente caddy publica 80/tcp e 443/tcp; Postgres/Qdrant sem porta publicada."""
    resolved = resolve_compose_config(tmp_path, profiles=("ops", "langfuse"))
    services = resolved["services"]

    caddy_ports = services["caddy"].get("ports") or []
    published_targets = {(int(p["target"]), str(p.get("protocol", "tcp")).lower()) for p in caddy_ports}
    assert published_targets == {(80, "tcp"), (443, "tcp")}, f"Portas inesperadas no caddy: {caddy_ports}"

    for name, cfg in services.items():
        if name == "caddy":
            continue
        assert not cfg.get("ports"), f"Serviço {name} não pode publicar portas no host: {cfg.get('ports')}"


def test_redes_isolamento_backend_interno_e_proxy_confiavel(tmp_path: Path) -> None:
    """DEP-TOP-001: backend internal:true, Postgres/Qdrant isolados e Uvicorn confia só no IP fixo do caddy."""
    resolved = resolve_compose_config(tmp_path)
    networks = resolved.get("networks", {})
    assert "backend" in networks and networks["backend"].get("internal") is True, (
        "Rede backend deve ser internal: true"
    )
    assert "edge" in networks and networks["edge"].get("internal") is True, (
        "Rede edge deve ser internal: true (B4)"
    )
    assert "public" in networks and not networks["public"].get("internal"), (
        "Rede public deve ser externa apenas para o caddy (B4)"
    )
    assert "egress" in networks

    services = resolved["services"]
    assert set(services["app-postgres"]["networks"].keys()) == {"backend"}
    assert set(services["qdrant"]["networks"].keys()) == {"backend"}
    assert set(services["web"]["networks"].keys()) == {"edge"}
    assert set(services["caddy"]["networks"].keys()) == {"edge", "public"}

    caddy_edge = services["caddy"]["networks"]["edge"] or {}
    caddy_ip = caddy_edge.get("ipv4_address")
    assert caddy_ip, "caddy precisa de ipv4_address fixo na rede edge"

    api_cmd = services["api"].get("command")
    cmd_str = " ".join(api_cmd) if isinstance(api_cmd, list) else str(api_cmd or "")
    assert "--proxy-headers" in cmd_str, "api precisa de --proxy-headers"
    assert f"--forwarded-allow-ips" in cmd_str and caddy_ip in cmd_str, (
        f"api precisa confiar apenas no IP fixo do caddy ({caddy_ip}); comando atual: {cmd_str}"
    )
    assert "--no-server-header" in cmd_str, "api precisa de --no-server-header"


def test_limites_de_memoria_healthchecks_restart_e_endurecimento(tmp_path: Path) -> None:
    """DEP-TOP-001: mem_limit, healthcheck, restart, stop_grace_period, read_only, cap_drop e digests."""
    resolved = resolve_compose_config(tmp_path)
    services = resolved["services"]

    continuous = ("app-postgres", "qdrant", "api", "worker", "web", "caddy")
    for name in continuous:
        cfg = services[name]
        assert cfg.get("restart") == "unless-stopped", f"{name} deve usar restart: unless-stopped"
        hc = cfg.get("healthcheck") or {}
        assert hc and not hc.get("disable"), f"{name} precisa de healthcheck ativo"
        assert _service_mem_limit_bytes(cfg) is not None, f"{name} precisa de limite de memória"

    assert services["migrate"].get("restart") == "no", "migrate deve usar restart: 'no'"
    assert _service_mem_limit_bytes(services["migrate"]) is not None, "migrate precisa de limite de memória"

    assert parse_duration_seconds(services["api"].get("stop_grace_period", 0)) >= 240
    assert parse_duration_seconds(services["worker"].get("stop_grace_period", 0)) >= 600

    worker_mem = _service_mem_limit_bytes(services["worker"])
    worker_env_mem = int(services["worker"]["environment"].get("WORKER_MEMORY_BYTES", 4 * 1024**3))
    assert worker_mem is not None and worker_env_mem < worker_mem, (
        f"WORKER_MEMORY_BYTES ({worker_env_mem}) deve ficar abaixo do limite de memória do worker ({worker_mem})"
    )

    for name in ("api", "worker", "web", "migrate"):
        cfg = services[name]
        assert cfg.get("read_only") is True, f"{name} deve rodar com read_only: true"
        assert "ALL" in (cfg.get("cap_drop") or []), f"{name} deve ter cap_drop: [ALL]"
        assert "no-new-privileges:true" in (cfg.get("security_opt") or []), (
            f"{name} deve ter security_opt: [no-new-privileges:true]"
        )

    assert "ALL" in (services["caddy"].get("cap_drop") or [])
    assert "NET_BIND_SERVICE" in (services["caddy"].get("cap_add") or [])

    for name in ("app-postgres", "qdrant", "caddy"):
        image = str(services[name].get("image", ""))
        assert "@sha256:" in image, f"Imagem de {name} precisa ser fixada por digest (@sha256:...): {image}"


def test_ordem_dependencias_migrate_antes_de_api_e_worker(tmp_path: Path) -> None:
    """DEP-TOP-001: migrate espera app-postgres saudável; api/worker esperam migrate concluir com sucesso."""
    resolved = resolve_compose_config(tmp_path)
    services = resolved["services"]

    mig_deps = services["migrate"].get("depends_on") or {}
    assert mig_deps.get("app-postgres", {}).get("condition") == "service_healthy"

    for app_svc in ("api", "worker"):
        deps = services[app_svc].get("depends_on") or {}
        assert deps.get("migrate", {}).get("condition") == "service_completed_successfully", (
            f"{app_svc} deve depender de migrate com condition: service_completed_successfully"
        )
        assert deps.get("qdrant", {}).get("condition") == "service_healthy", (
            f"{app_svc} deve depender de qdrant com condition: service_healthy"
        )

    web_deps = services["web"].get("depends_on") or {}
    assert web_deps.get("api", {}).get("condition") == "service_healthy"

    caddy_deps = services["caddy"].get("depends_on") or {}
    assert caddy_deps.get("api", {}).get("condition") == "service_healthy"
    assert caddy_deps.get("web", {}).get("condition") == "service_healthy"


@pytest.mark.stack
def test_migrate_sobe_banco_vazio_ate_head_e_termina_com_zero(tmp_path: Path) -> None:
    """DEP-TOP-001 (cenário 1): banco vazio sobe com migrate até a cabeça do Alembic e termina com código 0."""
    ensure_api_image_built(tmp_path)
    env = sample_prod_env()
    env_file = write_env_file(tmp_path, env)

    with disposable_compose_project("dep-top-mig", env_file) as project:
        pg_up = run_compose(
            env_file,
            ["up", "-d", "--wait", "app-postgres"],
            project=project,
            check=False,
            timeout=180,
        )
        assert pg_up.returncode == 0, f"app-postgres falhou:\nSTDOUT:\n{pg_up.stdout}\nSTDERR:\n{pg_up.stderr}"

        mig = run_compose(
            env_file,
            ["run", "--rm", "--no-deps", "migrate"],
            project=project,
            check=False,
            timeout=180,
        )
        assert mig.returncode == 0, f"migrate falhou (exit {mig.returncode}):\nSTDOUT:\n{mig.stdout}\nSTDERR:\n{mig.stderr}"

        rev_proc = run_compose(
            env_file,
            [
                "exec",
                "-T",
                "-e",
                f"PGPASSWORD={env['APP_POSTGRES_APP_PASSWORD']}",
                "app-postgres",
                "psql",
                "-U",
                env["APP_POSTGRES_APP_USER"],
                "-d",
                env["APP_POSTGRES_DB"],
                "-tAc",
                "SELECT version_num FROM alembic_version",
            ],
            project=project,
            check=False,
            timeout=30,
        )
        assert rev_proc.returncode == 0, f"Falha ao consultar alembic_version: {rev_proc.stderr}"
        assert rev_proc.stdout.strip() == _alembic_code_head()


@pytest.mark.stack
def test_migracao_com_falha_impede_subida_de_api_e_worker(tmp_path: Path) -> None:
    """DEP-TOP-001 (cenário 2): quando migrate falha, api e worker não iniciam."""
    ensure_api_image_built(tmp_path)
    env = sample_prod_env()
    env_file = write_env_file(tmp_path, env)

    # Força falha real do serviço migrate com senha inválida de migração
    override = tmp_path / "override-fail-migrate.yaml"
    override.write_text(
        yaml.safe_dump(
            {
                "services": {
                    "migrate": {
                        "environment": {
                            "APP_POSTGRES_PASSWORD": "senha-propositalmente-errada",
                        }
                    },
                    # Evita construir a imagem completa do worker só para provar que ele não inicia
                    "worker": {
                        "image": f"ghcr.io/caiquesbrito/training-system/api:{env['IMAGE_TAG']}",
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    with disposable_compose_project("dep-top-fail", env_file, extra_files=(override,)) as project:
        up = run_compose(
            env_file,
            ["up", "-d", "api", "worker"],
            project=project,
            extra_files=(override,),
            check=False,
            timeout=180,
        )
        assert up.returncode != 0, "Subida de api/worker deveria falhar quando migrate falha"

        ps = run_compose(
            env_file,
            ["ps", "-a", "--format", "json"],
            project=project,
            extra_files=(override,),
            check=True,
            timeout=30,
        )
        containers = [json.loads(line) for line in ps.stdout.splitlines() if line.strip()]
        by_service = {c.get("Service"): c for c in containers}

        assert "migrate" in by_service, f"Contêiner migrate não encontrado em ps: {containers}"
        assert by_service["migrate"].get("State") == "exited"
        assert int(by_service["migrate"].get("ExitCode", 0)) != 0

        for blocked in ("api", "worker"):
            if blocked in by_service:
                assert by_service[blocked].get("State") not in ("running", "restarting", "exited"), (
                    f"{blocked} iniciou apesar da falha do migrate: {by_service[blocked]}"
                )
