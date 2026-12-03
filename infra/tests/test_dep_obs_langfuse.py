"""Verificações de DEP-OBS-001 — subida saudável e provisionamento declarativo do Langfuse em produção (T-041)."""

from __future__ import annotations

import base64
from collections.abc import Iterable
import inspect
import json
from pathlib import Path
import re
import secrets
import subprocess

import pytest
import yaml

from conftest import (
    ENV_PROD_EXAMPLE,
    INFRA_DIR,
    disposable_compose_project,
    parse_memory_bytes,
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

LANGFUSE_SECRET_CANARY_VARS = (
    "LANGFUSE_INIT_USER_PASSWORD",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_NEXTAUTH_SECRET",
    "LANGFUSE_SALT",
    "LANGFUSE_ENCRYPTION_KEY",
    "LANGFUSE_POSTGRES_PASSWORD",
    "LANGFUSE_CLICKHOUSE_PASSWORD",
    "LANGFUSE_REDIS_AUTH",
    "LANGFUSE_MINIO_ROOT_PASSWORD",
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

_CREDENTIAL_PATTERNS = (
    re.compile(r"(Authorization\s*[:=]\s*(?:Basic|Bearer)\s+)[A-Za-z0-9+/=._-]+", re.IGNORECASE),
    re.compile(r"(\b(?:Basic|Bearer)\s+)[A-Za-z0-9+/=._-]{12,}"),
    re.compile(r"(\bLF_AUTH_B64=)[A-Za-z0-9+/=]+"),
    re.compile(r"\b(?:pk|sk)-lf-[A-Za-z0-9_-]+"),
    re.compile(r"(\b(?:password|passwd|secret|token)\s*[:=]\s*['\"]?)([^'\"\s,&;]+)", re.IGNORECASE),
)


def _sanitize_diagnostic(text: str, secrets_to_redact: Iterable[str] = ()) -> str:
    """Remove credenciais, chaves, senhas e cabeçalhos Authorization antes de emitir diagnósticos."""
    sanitized = text
    for raw_secret in secrets_to_redact:
        if not raw_secret:
            continue
        sanitized = sanitized.replace(raw_secret, "[REDACTED]")
        b64_secret = base64.b64encode(raw_secret.encode("utf-8")).decode("ascii")
        if len(b64_secret) >= 8:
            sanitized = sanitized.replace(b64_secret, "[REDACTED]")
    for pattern in _CREDENTIAL_PATTERNS:
        if pattern.groups == 1:
            sanitized = pattern.sub(r"\1[REDACTED]", sanitized)
        elif pattern.groups >= 2:
            sanitized = pattern.sub(r"\1[REDACTED]", sanitized)
        else:
            sanitized = pattern.sub("[REDACTED]", sanitized)
    return sanitized


def _assert_no_canary_leak(
    text: str,
    canary_map: dict[str, str],
    *,
    source_label: str,
) -> None:
    """Falha com pytest.fail(pytrace=False) se algum canário aparecer, nomeando apenas o canário e a origem."""
    for secret_name, secret_val in canary_map.items():
        if secret_val and secret_val in text:
            pytest.fail(
                f"Vazamento de {secret_name} detectado em {source_label} (valor e saída omitidos)",
                pytrace=False,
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


def test_harness_sanitiza_credenciais_em_diagnosticos_e_nao_passa_segredos_em_args() -> None:
    """R1 (T-041): diagnósticos do harness nunca imprimem Authorization, chaves, senhas nem passam segredos via -e."""
    pub = "pk-lf-canary1234567890"
    sec = "sk-lf-canary9876543210"
    pwd = "Canary-Pass-2026!#99"
    pair_b64 = base64.b64encode(f"{pub}:{sec}".encode("utf-8")).decode("ascii")

    sample = (
        f"Authorization: Basic {pair_b64}\n"
        f"Authorization: Bearer tok_super_secret_value_12345\n"
        f"LF_AUTH_B64={pair_b64}\n"
        f"keys={pub} {sec}\n"
        f"password={pwd}\n"
    )
    redacted = _sanitize_diagnostic(sample, [pub, sec, pwd, f"{pub}:{sec}"])
    for leaked in (pub, sec, pwd, pair_b64, "tok_super_secret_value_12345"):
        assert leaked not in redacted
    assert "[REDACTED]" in redacted

    # A função de prova com pilha real não deve passar variáveis/credenciais via `exec -T -e`
    stack_source = inspect.getsource(test_perfil_langfuse_sobe_saudavel_sem_reinicio_e_provisiona_declarativamente)
    assert re.search(r'["\']exec["\']\s*,\s*["\']-T["\']\s*,\s*["\']-e["\']', stack_source) is None
    assert "LF_AUTH_B64" not in stack_source


def test_falha_de_canario_nao_expoe_valor_nem_saida_bruta() -> None:
    """A1 (T-041 R4): falha simulada de vazamento nomeia canário e serviço via pytest.fail sem expor valor nem saída."""
    canary_val = "sk-lf-simulated-leak-9f8e7d6c5b4a"
    raw_output = f"langfuse-web | debug line leaked={canary_val} raw-context-marker"
    with pytest.raises(pytest.fail.Exception) as exc_info:
        _assert_no_canary_leak(
            raw_output,
            {"canario_7": canary_val},
            source_label="logs do servico langfuse-web",
        )
    msg = str(exc_info.value)
    assert "canario_7" in msg
    assert "langfuse-web" in msg
    assert canary_val not in msg
    assert "raw-context-marker" not in msg


def test_overlay_langfuse_exige_todas_variaveis_init_e_mapeia_em_langfuse_web(tmp_path: Path) -> None:
    """DEP-OBS-001: compose config com overlay exige todos os segredos/campos LANGFUSE_INIT_* e preserva pilha básica sem eles."""
    # 1. Pilha básica (sem overlay) continua resolvendo sem LANGFUSE_INIT_*
    base_env = {k: v for k, v in _sample_langfuse_init_env().items() if not k.startswith("LANGFUSE_")}
    for var in LANGFUSE_INIT_REQUIRED_VARS:
        base_env[var] = ""
    base_env_file = write_env_file(tmp_path, base_env, name=".env.base-sem-langfuse")
    base_res = run_compose(base_env_file, ["config", "-q"], check=False, timeout=60)
    base_rc = base_res.returncode
    assert base_rc == 0, _sanitize_diagnostic(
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
            rc = res.returncode
            combined = f"{res.stdout}\n{res.stderr}"
            canaries = [env[v] for v in LANGFUSE_SECRET_CANARY_VARS if env.get(v)]
            assert rc != 0, (
                f"compose.langfuse.yaml aceitou {missing} {variant_name} no perfil langfuse"
            )
            if missing not in combined:
                pytest.fail(
                    _sanitize_diagnostic(
                        f"Erro do compose não nomeou {missing} ({variant_name}):\n{combined}",
                        canaries,
                    ),
                    pytrace=False,
                )
            # Nenhum segredo pode vazar na saída de erro (sem imprimir valores nem saída crua)
            active_canaries = {
                secret_var: env[secret_var]
                for secret_var in LANGFUSE_SECRET_CANARY_VARS
                if secret_var != missing and env.get(secret_var)
            }
            _assert_no_canary_leak(
                combined,
                active_canaries,
                source_label=f"erro de compose config ({missing} {variant_name})",
            )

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
    ok_rc = res_ok.returncode
    assert ok_rc == 0, _sanitize_diagnostic(
        f"compose config com overlay falhou:\n{res_ok.stdout}\n{res_ok.stderr}",
        [full_env[v] for v in LANGFUSE_SECRET_CANARY_VARS if full_env.get(v)],
    )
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
    env = _sample_langfuse_init_env()
    env_file = write_env_file(tmp_path, env, name=".env.mem-langfuse")
    res = run_compose(
        env_file,
        ["config"],
        extra_files=(COMPOSE_LANGFUSE,),
        profiles=("langfuse",),
        check=False,
        timeout=60,
    )
    rc = res.returncode
    assert rc == 0, _sanitize_diagnostic(
        f"compose config falhou:\n{res.stdout}\n{res.stderr}",
        [env[v] for v in LANGFUSE_SECRET_CANARY_VARS if env.get(v)],
    )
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
    """DEP-OBS-001: perfil langfuse sobe saudável (RestartCount 0), provisiona org/projeto/chaves/usuário admin com senha e mantém logs sem segredos."""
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
    canary_map: dict[str, str] = {var: env[var] for var in LANGFUSE_SECRET_CANARY_VARS}
    canary_map["LANGFUSE_BASIC_AUTH_PAIR"] = f"{pub_key}:{sec_key}"
    canary_map["LANGFUSE_BASIC_AUTH_B64"] = base64.b64encode(f"{pub_key}:{sec_key}".encode("utf-8")).decode("ascii")
    canaries = list(canary_map.values())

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
        up_rc = up.returncode
        assert up_rc == 0, _sanitize_diagnostic(
            f"Perfil langfuse falhou em `up -d --wait` (exit {up_rc}):\n"
            f"STDOUT:\n{up.stdout}\nSTDERR:\n{up.stderr}",
            canaries,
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

        # 2. Conferir provisionamento declarativo de projeto e chaves via API pública autenticada
        # (lê as chaves do ambiente interno do contêiner, sem passar credenciais em argumentos)
        probe_projects_js = (
            "const host = process.env.HOSTNAME || '127.0.0.1';"
            "const pk = process.env.LANGFUSE_INIT_PROJECT_PUBLIC_KEY;"
            "const sk = process.env.LANGFUSE_INIT_PROJECT_SECRET_KEY;"
            "const auth = Buffer.from(`${pk}:${sk}`).toString('base64');"
            "fetch(`http://${host}:3000/api/public/projects`, { headers: { Authorization: `Basic ${auth}` } })"
            ".then(async r => {"
            "  const body = await r.text();"
            "  console.log(JSON.stringify({ status: r.status, body }));"
            "  process.exit(r.status === 200 ? 0 : 1);"
            "})"
            ".catch(err => { console.error(String(err)); process.exit(1); });"
        )
        api_probe = run_compose(
            env_file,
            ["exec", "-T", "langfuse-web", "node", "-e", probe_projects_js],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=30,
        )
        api_rc = api_probe.returncode
        assert api_rc == 0, _sanitize_diagnostic(
            f"Consulta autenticada GET /api/public/projects falhou (exit {api_rc}):\n"
            f"STDOUT:\n{api_probe.stdout}\nSTDERR:\n{api_probe.stderr}",
            canaries,
        )
        probe_payload = json.loads(api_probe.stdout.strip().splitlines()[-1])
        assert probe_payload["status"] == 200
        projects_doc = json.loads(probe_payload["body"])
        projects = projects_doc.get("data") or []
        matching = [p for p in projects if p.get("id") == proj_id]
        assert matching, f"Projeto {proj_id} não encontrado na resposta de /api/public/projects"
        assert matching[0].get("name") == proj_name

        # 3. Comprovar login real do usuário inicial com a senha provisionada, rejeição de senha incorreta
        # e papel de administrador (OWNER) na organização e no projeto (lendo credenciais do ambiente interno)
        probe_login_js = (
            "const host = process.env.HOSTNAME || '127.0.0.1';"
            "const base = `http://${host}:3000`;"
            "const email = process.env.LANGFUSE_INIT_USER_EMAIL;"
            "const goodPass = process.env.LANGFUSE_INIT_USER_PASSWORD;"
            "const getCookies = (r) => (typeof r.headers.getSetCookie === 'function' ? r.headers.getSetCookie() : []);"
            "async function tryLogin(password) {"
            "  const csrfRes = await fetch(`${base}/api/auth/csrf`);"
            "  const csrfJson = await csrfRes.json();"
            "  const csrfCookies = getCookies(csrfRes).map(c => c.split(';')[0]).join('; ');"
            "  const form = new URLSearchParams({ csrfToken: csrfJson.csrfToken, email, password, json: 'true' });"
            "  const loginRes = await fetch(`${base}/api/auth/callback/credentials`, {"
            "    method: 'POST',"
            "    headers: { 'Content-Type': 'application/x-www-form-urlencoded', Cookie: csrfCookies },"
            "    body: form.toString(),"
            "    redirect: 'manual',"
            "  });"
            "  const setCookies = getCookies(loginRes);"
            "  const sessionCookie = setCookies.find(c => /next-auth\\.session-token=[^;]+/.test(c));"
            "  if (!sessionCookie) {"
            "    return { ok: false, status: loginRes.status, hasSessionCookie: false };"
            "  }"
            "  const sessRes = await fetch(`${base}/api/auth/session`, {"
            "    headers: { Cookie: sessionCookie.split(';')[0] },"
            "  });"
            "  const sess = await sessRes.json();"
            "  const user = sess && sess.user ? sess.user : null;"
            "  const orgs = (user && Array.isArray(user.organizations) ? user.organizations : []).map(o => ({"
            "    id: o.id, name: o.name, role: o.role,"
            "    projects: (Array.isArray(o.projects) ? o.projects : []).map(p => ({ id: p.id, name: p.name, role: p.role })),"
            "  }));"
            "  return { ok: Boolean(user && user.email), status: loginRes.status, hasSessionCookie: true, email: user ? user.email : null, organizations: orgs };"
            "}"
            "(async () => {"
            "  const good = await tryLogin(goodPass);"
            "  const bad = await tryLogin(`${goodPass}-wrong`);"
            "  console.log(JSON.stringify({ good, bad }));"
            "  process.exit(good.ok && !bad.ok ? 0 : 1);"
            "})().catch(err => { console.error(String(err)); process.exit(1); });"
        )
        login_probe = run_compose(
            env_file,
            ["exec", "-T", "langfuse-web", "node", "-e", probe_login_js],
            project=project,
            extra_files=(COMPOSE_LANGFUSE,),
            profiles=("langfuse",),
            check=False,
            timeout=30,
        )
        login_rc = login_probe.returncode
        assert login_rc == 0, _sanitize_diagnostic(
            f"Sonda de login do usuário inicial falhou (exit {login_rc}):\n"
            f"STDOUT:\n{login_probe.stdout}\nSTDERR:\n{login_probe.stderr}",
            canaries,
        )
        login_result = json.loads(login_probe.stdout.strip().splitlines()[-1])
        assert login_result["good"]["ok"] is True
        assert login_result["good"]["hasSessionCookie"] is True
        assert login_result["good"]["email"] == user_email
        assert login_result["bad"]["ok"] is False
        assert login_result["bad"]["hasSessionCookie"] is False

        orgs = login_result["good"]["organizations"]
        org_match = [o for o in orgs if o.get("id") == org_id]
        assert org_match, f"Organização {org_id} não retornada na sessão autenticada: {orgs}"
        assert org_match[0].get("name") == org_name
        assert org_match[0].get("role") in ("OWNER", "ADMIN"), (
            f"Papel da organização não é administrador: {org_match[0].get('role')!r}"
        )
        sess_projects = org_match[0].get("projects") or []
        sess_proj_match = [p for p in sess_projects if p.get("id") == proj_id]
        assert sess_proj_match, f"Projeto {proj_id} não listado na sessão do administrador: {sess_projects}"
        assert sess_proj_match[0].get("role") in ("OWNER", "ADMIN"), (
            f"Papel no projeto não é administrador: {sess_proj_match[0].get('role')!r}"
        )

        # 4. Conferir papel de administrador e presença de hash no Postgres do Langfuse (sem selecionar o hash)
        sql = (
            "SELECT o.id, o.name, u.email, m.role, (u.password IS NOT NULL AND length(u.password) > 20) "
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
        pg_rc = pg_check.returncode
        assert pg_rc == 0, _sanitize_diagnostic(
            f"Consulta ao langfuse-postgres falhou (exit {pg_rc}): {pg_check.stderr}",
            canaries,
        )
        row = pg_check.stdout.strip()
        assert row == f"{org_id}|{org_name}|{user_email}|OWNER|t", (
            f"Organização/usuário/papel inicial não provisionados como esperado: {row!r}"
        )

        # 5. Prova de confidencialidade nos logs reais dos 6 serviços e na saída de subida (sem imprimir canários)
        _assert_no_canary_leak(
            f"{up.stdout}\n{up.stderr}",
            canary_map,
            source_label="saida de inicializacao (up -d --wait)",
        )
        total_log_chars = 0
        for svc in LANGFUSE_SERVICES:
            logs_res = run_compose(
                env_file,
                ["logs", "--no-color", svc],
                project=project,
                extra_files=(COMPOSE_LANGFUSE,),
                profiles=("langfuse",),
                check=False,
                timeout=60,
            )
            logs_rc = logs_res.returncode
            assert logs_rc == 0, f"Coleta de `docker compose logs {svc}` falhou (exit {logs_rc})"
            total_log_chars += len(logs_res.stdout.strip())
            _assert_no_canary_leak(
                f"{logs_res.stdout}\n{logs_res.stderr}",
                canary_map,
                source_label=f"logs do servico {svc}",
            )
        assert total_log_chars > 0, "Logs coletados dos serviços do Langfuse vieram vazios"
