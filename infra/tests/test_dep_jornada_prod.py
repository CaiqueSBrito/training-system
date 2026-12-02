"""Verificações de DEP-RUN-001, DEP-PRX-001 e DEP-BKP-001 — runbook e jornada completa pela pilha de produção (T-035)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import time
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx
import pytest
import yaml

from conftest import (
    REPO_ROOT,
    disposable_compose_project,
    find_free_port,
    require_compose_prod,
    run_compose,
    sample_prod_env,
    write_env_file,
)

RUNBOOK_DEPLOY = REPO_ROOT / "docs" / "operacao" / "deploy.md"
DOTENV_FILE = REPO_ROOT / ".env"

_SESSION_COOKIE_NAME = "__Host-training_session"

_REAL_ENV_PASSTHROUGH_KEYS = (
    "OPENROUTER_API_KEY",
    "GENERATION_MODEL",
    "INPUT_JUDGE_MODEL",
    "OUTPUT_JUDGE_MODEL",
    "INGESTION_JUDGE_MODEL",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIM",
    "EMBEDDING_FORMAT_VERSION",
    "RERANKER_MODEL",
    "LLM_TIMEOUT_SECONDS",
)

_SAMPLE_DOCUMENT_FILENAME = "mitocondrias-respiracao.md"
_SAMPLE_DOCUMENT_BYTES = (
    "# Mitocondrias e Respiracao Celular\n\n"
    "As mitocondrias sao organelas responsaveis pela respiracao celular aerobia "
    "em celulas eucarioticas. Elas possuem dupla membrana: a membrana externa e lisa "
    "e permeavel a pequenas moleculas, enquanto a membrana interna forma pregas "
    "chamadas cristas mitocondriais, que aumentam a area de superficie.\n\n"
    "## Ciclo de Krebs e Cadeia Respiratoria\n\n"
    "Na matriz mitocondrial ocorre o ciclo de Krebs, produzindo NADH e FADH2. "
    "Essas coenzimas doam eletrons na cadeia transportadora de eletrons localizada "
    "nas cristas mitocondriais, impulsionando a fosforilacao oxidativa e a sintese "
    "da maior parte do ATP celular.\n"
).encode("utf-8")


def _read_dotenv_silently(path: Path) -> dict[str, str]:
    """Lê pares KEY=VALUE do .env local sem imprimir nem expor segredos."""
    if not path.is_file():
        return {}
    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            parsed[key] = value
    return parsed


def _resolve_real_llm_env() -> dict[str, str]:
    """Resolve variáveis reais de LLM a partir do ambiente e do .env local (sem imprimir valores)."""
    dotenv_values = _read_dotenv_silently(DOTENV_FILE)
    resolved: dict[str, str] = {}
    for key in ("GEMINI_API_KEY", *_REAL_ENV_PASSTHROUGH_KEYS):
        value = os.environ.get(key) or dotenv_values.get(key) or ""
        if value.strip():
            resolved[key] = value.strip()
    return resolved


def _write_caddy_ports_override(directory: Path, name: str, http_port: int, https_port: int) -> Path:
    """Gera override mínimo trocando apenas as portas publicadas do Caddy para portas efêmeras."""
    override_doc = {
        "services": {
            "caddy": {
                "ports": [
                    f"127.0.0.1:{http_port}:80",
                    f"127.0.0.1:{https_port}:443",
                ],
            }
        }
    }
    raw = yaml.safe_dump(override_doc, sort_keys=False)
    raw = raw.replace("ports:\n", "ports: !override\n")
    path = directory / name
    path.write_text(raw, encoding="utf-8")
    return path


def _extract_caddy_internal_ca(
    env_file: Path,
    project: str,
    override_path: Path,
    dest: Path,
    attempts: int = 30,
) -> Path:
    """Extrai a CA interna gerada pelo Caddy para validação TLS real no cliente HTTP."""
    for _ in range(attempts):
        proc = run_compose(
            env_file,
            ["exec", "-T", "caddy", "cat", "/data/caddy/pki/authorities/local/root.crt"],
            project=project,
            extra_files=(override_path,),
            check=False,
            timeout=15,
        )
        if proc.returncode == 0 and "BEGIN CERTIFICATE" in proc.stdout:
            dest.write_text(proc.stdout, encoding="utf-8")
            return dest
        time.sleep(0.5)
    raise AssertionError("Não foi possível extrair a CA interna do Caddy (/data/caddy/pki/authorities/local/root.crt)")


def _assert_host_session_cookie(set_cookie_headers: list[str]) -> None:
    """Confere que o login emite o cookie __Host-training_session com atributos de segurança obrigatórios."""
    matching = [h for h in set_cookie_headers if h.startswith(f"{_SESSION_COOKIE_NAME}=")]
    assert matching, f"Cookie {_SESSION_COOKIE_NAME} ausente nos cabeçalhos Set-Cookie"
    cookie_header = matching[-1]
    lower = cookie_header.lower()
    assert "secure" in lower, "Cookie __Host- deve conter atributo Secure"
    assert "httponly" in lower, "Cookie __Host- deve conter atributo HttpOnly"
    assert "path=/" in lower, "Cookie __Host- deve conter Path=/"
    assert "domain=" not in lower, "Cookie __Host- não pode definir atributo Domain"


def _parse_sse_stream(
    response: httpx.Response,
) -> list[tuple[str, dict[str, Any], float]]:
    """Lê um stream SSE incrementalmente, registrando o instante monotônico de chegada de cada evento."""
    events: list[tuple[str, dict[str, Any], float]] = []
    event_name: str | None = None
    data_lines: list[str] = []

    for line in response.iter_lines():
        if line == "":
            if event_name is not None and data_lines:
                payload = json.loads("\n".join(data_lines))
                events.append((event_name, payload, time.monotonic()))
            event_name = None
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())

    if event_name is not None and data_lines:
        payload = json.loads("\n".join(data_lines))
        events.append((event_name, payload, time.monotonic()))

    return events


def _extract_document_version_ids(obj: Any) -> set[str]:
    """Extrai recursivamente todos os valores de document_version_id de uma estrutura JSON."""
    found: set[str] = set()
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "document_version_id" and isinstance(value, str) and value:
                found.add(value)
            else:
                found.update(_extract_document_version_ids(value))
    elif isinstance(obj, list):
        for item in obj:
            found.update(_extract_document_version_ids(item))
    return found


def test_runbook_deploy_existe_e_cobre_secoes_obrigatorias() -> None:
    """DEP-RUN-001: runbook existe, cobre todas as seções exigidas pelo delta e não contém segredos."""
    assert RUNBOOK_DEPLOY.is_file(), f"Runbook ausente: {RUNBOOK_DEPLOY.relative_to(REPO_ROOT)}"
    text = RUNBOOK_DEPLOY.read_text(encoding="utf-8")
    lower = text.lower()

    required_topics = {
        "pré-requisitos / provisionamento (VM x86-64, São Paulo, 16 GiB / 32 GiB)": (
            "x86-64" in lower and "são paulo" in lower and "16 gib" in lower and "32 gib" in lower
        ),
        "LGPD e cláusulas-padrão da ANPD como responsabilidade do humano": (
            "lgpd" in lower and "anpd" in lower and "19/2024" in lower and "humano" in lower
        ),
        "segredos sem valores (.env.production.example, 0600, API_COOKIE_SECURE, API_CSRF_SECRET)": (
            ".env.production.example" in text
            and "0600" in text
            and "API_COOKIE_SECURE" in text
            and "API_CSRF_SECRET" in text
            and "API_ATTEMPT_KEY_SECRET" in text
        ),
        "primeira subida (compose.prod.yaml e up -d --wait)": (
            "infra/compose.prod.yaml" in text and "up -d --wait" in text
        ),
        "migração (migrate, migrar.py, grants.sql)": (
            "migrate" in text and "migrar.py" in text and "grants.sql" in text
        ),
        "atualização sem perda (IMAGE_TAG)": ("IMAGE_TAG" in text and "atualiza" in lower),
        "backup e restauração (backup-host.sh, restaurar-host.sh, CONFIRM_WIPE_VOLUMES=SIM, systemd timer)": (
            "infra/backup/backup-host.sh" in text
            and "infra/backup/restaurar-host.sh" in text
            and "CONFIRM_WIPE_VOLUMES=SIM" in text
            and "training-backup.timer" in text
        ),
        "rotação de segredos e chaves (ALTER ROLE)": (
            "rotação" in lower and "ALTER ROLE" in text
        ),
        "reversão / rollback": ("revers" in lower or "rollback" in lower),
    }

    missing = [topic for topic, ok in required_topics.items() if not ok]
    assert not missing, f"Seções/elementos obrigatórios ausentes em docs/operacao/deploy.md: {missing}"

    # Garante ausência de chaves reais no runbook
    assert not re.search(r"AIza[0-9A-Za-z_\-]{20,}", text), "Possível chave Gemini detectada no runbook"
    assert not re.search(r"sk-or-v1-[0-9A-Za-z]{20,}", text), "Possível chave OpenRouter detectada no runbook"


def test_runbook_registra_medicoes_empiricas_da_prova_local() -> None:
    """DEP-RUN-001 (design §11, ADR-0019): runbook deve registrar pico de memória por serviço e RTO medidos."""
    assert RUNBOOK_DEPLOY.is_file(), f"Runbook ausente: {RUNBOOK_DEPLOY.relative_to(REPO_ROOT)}"
    text = RUNBOOK_DEPLOY.read_text(encoding="utf-8")

    assert "[A preencher" not in text, (
        "Runbook ainda contém placeholders pendentes da Fase 2 (medições empíricas de memória e RTO)"
    )
    assert re.search(r"(?i)rto.*\d+", text), "Runbook deve registrar valor numérico do RTO medido na restauração"
    for service in ("api", "worker", "web", "caddy", "app-postgres", "qdrant"):
        assert re.search(rf"(?i)\b{re.escape(service)}\b.*?(mib|gib|mb|gb)", text), (
            f"Runbook deve registrar a medição de memória do serviço {service!r} na prova local"
        )


_MIN_SSE_INCREMENTAL_SPAN_SECONDS = 0.5

_OPENROUTER_MODEL_KEYS = (
    "GENERATION_MODEL",
    "INPUT_JUDGE_MODEL",
    "OUTPUT_JUDGE_MODEL",
    "INGESTION_JUDGE_MODEL",
)

_DEFAULT_MODELS = {
    "GENERATION_MODEL": "gemini-3.1-flash-lite",
    "INPUT_JUDGE_MODEL": "gemini/gemini-3.1-flash-lite",
    "OUTPUT_JUDGE_MODEL": "openrouter/anthropic/claude-haiku-5.5",
    "INGESTION_JUDGE_MODEL": "gemini/gemini-3.1-flash-lite",
}


def _needs_openrouter(llm_env: dict[str, str]) -> bool:
    """Retorna True se qualquer modelo efetivo da pilha usa o provedor OpenRouter."""
    for key in _OPENROUTER_MODEL_KEYS:
        model = (llm_env.get(key) or _DEFAULT_MODELS[key]).strip().lower()
        if model.startswith("openrouter/"):
            return True
    return False


def _recent_api_logs_sanitized(env_file: Path, project: str, override_path: Path, tail: int = 40) -> str:
    """Coleta últimas linhas de log da api para diagnóstico de falhas reais (ex.: 402/crédito), sem imprimir segredos."""
    proc = run_compose(
        env_file,
        ["logs", "--no-color", "--tail", str(tail), "api"],
        project=project,
        extra_files=(override_path,),
        check=False,
        timeout=30,
    )
    raw = (proc.stdout + "\n" + proc.stderr).strip()
    raw = re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[REDACTED_GEMINI_KEY]", raw)
    raw = re.sub(r"sk-or-v1-[0-9A-Za-z]{10,}", "[REDACTED_OPENROUTER_KEY]", raw)
    return raw


@pytest.mark.jornada_prod
def test_jornada_completa_producao_caddy_sse_linhagem_backup_e_restauracao(
    tmp_path: Path,
) -> None:
    """DEP-RUN-001, DEP-PRX-001, DEP-BKP-001: jornada real completa através do Caddy + backup e restauração em pilha nova."""
    require_compose_prod()

    llm_env = _resolve_real_llm_env()
    gemini_key = llm_env.get("GEMINI_API_KEY", "")
    if not gemini_key or gemini_key.startswith("test-"):
        pytest.skip(
            "GEMINI_API_KEY ausente no .env/ambiente: chamada real ao Gemini não executada (sem dublê no produto)."
        )

    if _needs_openrouter(llm_env):
        openrouter_key = llm_env.get("OPENROUTER_API_KEY", "")
        if not openrouter_key or openrouter_key.startswith("test-"):
            pytest.skip(
                "OPENROUTER_API_KEY ausente no .env/ambiente para o modelo OpenRouter configurado "
                "(ex.: OUTPUT_JUDGE_MODEL): chamada real não executada (sem dublê no produto)."
            )

    image_tag = os.environ.get("T035_IMAGE_TAG", "").strip()
    if not image_tag:
        pytest.skip(
            "T035_IMAGE_TAG não definido: informe a etiqueta das imagens da pilha de produção para executar a jornada completa."
        )

    backup_root = tmp_path / "backups"
    backup_root.mkdir(mode=0o777)
    os.chmod(backup_root, 0o777)

    # Segredos distintos e válidos (>= 32 bytes) para a pilha descartável
    attempt_secret = secrets.token_hex(32)
    csrf_secret = secrets.token_hex(32)

    env_overrides: dict[str, str | None] = {
        "IMAGE_TAG": image_tag,
        "SITE_ADDRESS": "localhost",
        "CADDY_TLS": "internal",
        "API_COOKIE_SECURE": "true",
        "API_DOCS_ENABLED": "false",
        "API_ATTEMPT_KEY_SECRET": attempt_secret,
        "API_CSRF_SECRET": csrf_secret,
        "BACKUP_HOST_DIR": str(backup_root),
        **llm_env,
    }
    env = sample_prod_env(**env_overrides)
    env_file = write_env_file(tmp_path, env, name=".env.prod.jornada")

    # Gera par de chaves age efêmero via contêiner backup (pública no backup; privada só na auditoria/restauração)
    with disposable_compose_project("jornada-bkp-keygen", env_file, profiles=("ops",)) as project_kg:
        kg = run_compose(
            env_file,
            ["run", "--rm", "--no-deps", "--entrypoint", "age-keygen", "backup"],
            project=project_kg,
            profiles=("ops",),
            check=False,
            timeout=60,
        )
    assert kg.returncode == 0, f"age-keygen falhou:\n{kg.stdout}\n{kg.stderr}"
    age_recipient = ""
    age_identity = ""
    for line in f"{kg.stdout}\n{kg.stderr}".splitlines():
        if line.startswith("# public key: "):
            age_recipient = line.split(": ", 1)[1].strip()
        elif line.startswith("AGE-SECRET-KEY-1"):
            age_identity = line.strip()
    assert age_recipient.startswith("age1") and age_identity.startswith("AGE-SECRET-KEY-1"), (
        "age-keygen não retornou par de chaves age válido"
    )

    env = sample_prod_env(**{**env_overrides, "BACKUP_AGE_RECIPIENT": age_recipient})
    env_file = write_env_file(tmp_path, env, name=".env.prod.jornada")
    mig_user = env["APP_POSTGRES_MIGRATOR_USER"]
    mig_pass = env["APP_POSTGRES_MIGRATOR_PASSWORD"]

    user_email = f"jornada.{uuid4().hex[:10]}@example.com"
    user_password = f"JornadaProd#{uuid4().hex[:12]}!9"
    session_id = f"sess-jornada-{uuid4().hex[:10]}"

    pedido_id: str
    document_version_id: str
    chat_turn_id: str
    first_item_id: str
    backup_name: str

    # =========================================================================
    # PILHA A: subida completa, jornada pelo Caddy (HTTP->HTTPS, cadastro,
    # login com __Host-, upload, worker até pronto, chat SSE incremental,
    # linhagem) e backup (parando worker -> backup -> religando worker).
    # =========================================================================
    http_port_a = find_free_port()
    https_port_a = find_free_port()
    override_a = _write_caddy_ports_override(tmp_path, "override-jornada-a.yaml", http_port_a, https_port_a)

    with disposable_compose_project(
        "jornada-src",
        env_file,
        extra_files=(override_a,),
        profiles=("ops",),
    ) as project_a:
        up_a = run_compose(
            env_file,
            ["up", "-d", "--wait"],
            project=project_a,
            extra_files=(override_a,),
            check=False,
            timeout=480,
        )
        assert up_a.returncode == 0, f"Subida da pilha A falhou:\nSTDOUT:\n{up_a.stdout}\nSTDERR:\n{up_a.stderr}"

        ca_cert_a = _extract_caddy_internal_ca(env_file, project_a, override_a, tmp_path / "caddy-root-a.crt")

        # 1. Redirecionamento HTTP -> HTTPS (DEP-PRX-001)
        with httpx.Client(follow_redirects=False, timeout=15.0) as plain:
            resp_http = plain.get(f"http://127.0.0.1:{http_port_a}/", headers={"Host": "localhost"})
            assert resp_http.status_code in (301, 308), (
                f"Esperado redirecionamento HTTP->HTTPS, obtido {resp_http.status_code}"
            )
            assert resp_http.headers.get("location", "").startswith("https://localhost")

        origin_a = f"https://localhost:{https_port_a}"
        with httpx.Client(verify=str(ca_cert_a), timeout=60.0) as client_a:
            # 2. Front-end web servido via HTTPS com HSTS (DEP-PRX-001)
            resp_web = client_a.get(f"{origin_a}/")
            assert resp_web.status_code == 200, f"Web retornou {resp_web.status_code}"
            assert "max-age=31536000" in resp_web.headers.get("strict-transport-security", "")

            # 3. Cadastro e login com cookie __Host-training_session (DEP-RUN-001)
            resp_reg = client_a.post(
                f"{origin_a}/api/auth/register",
                json={"email": user_email, "password": user_password},
                headers={"Origin": origin_a},
            )
            assert resp_reg.status_code == 201, f"Cadastro falhou ({resp_reg.status_code}): {resp_reg.text}"

            resp_login = client_a.post(
                f"{origin_a}/api/auth/login",
                data={"username": user_email, "password": user_password},
                headers={"Origin": origin_a},
            )
            assert resp_login.status_code == 200, f"Login falhou ({resp_login.status_code}): {resp_login.text}"
            _assert_host_session_cookie(resp_login.headers.get_list("set-cookie"))
            csrf_token = resp_login.json().get("csrf_token", "")
            assert csrf_token, "Login deve retornar csrf_token não vazio"

            resp_me = client_a.get(f"{origin_a}/api/users/me")
            assert resp_me.status_code == 200
            assert resp_me.json()["email"].lower() == user_email.lower()

            # 4. Envio de documento real pequeno e espera do worker até 'pronto'
            resp_upload = client_a.post(
                f"{origin_a}/api/documents",
                content=_SAMPLE_DOCUMENT_BYTES,
                headers={
                    "X-CSRF-Token": csrf_token,
                    "X-File-Name": quote(_SAMPLE_DOCUMENT_FILENAME),
                    "Content-Type": "text/markdown; charset=utf-8",
                },
            )
            assert resp_upload.status_code == 202, (
                f"Upload falhou ({resp_upload.status_code}): {resp_upload.text}"
            )
            upload_payload = resp_upload.json()
            pedido_id = str(upload_payload["pedido_id"])

            deadline = time.monotonic() + 240.0
            doc_status: dict[str, Any] = upload_payload
            while time.monotonic() < deadline:
                poll = client_a.get(f"{origin_a}/api/documents/{pedido_id}")
                assert poll.status_code == 200, f"Polling de documento falhou ({poll.status_code}): {poll.text}"
                doc_status = poll.json()
                estado = doc_status["estado"]
                if estado == "pronto":
                    break
                assert estado not in ("recusado", "falhou"), (
                    f"Ingestão terminou em estado inesperado: {doc_status}"
                )
                time.sleep(2.0)

            assert doc_status["estado"] == "pronto", (
                f"Documento não ficou pronto no prazo: ultimo estado={doc_status}"
            )
            document_version_id = str(doc_status["document_version_id"])
            assert document_version_id, "Documento pronto deve informar document_version_id"

            # 5. Chat SSE pelo Caddy: mede chegada incremental dos eventos (DEP-PRX-001, DEP-RUN-001)
            t_chat_start = time.monotonic()
            with client_a.stream(
                "POST",
                f"{origin_a}/api/chat",
                json={
                    "session_id": session_id,
                    "mensagem": (
                        "Crie 2 flashcards sobre a funcao das mitocondrias e a sintese de ATP "
                        "com base no documento enviado."
                    ),
                },
                headers={
                    "X-CSRF-Token": csrf_token,
                    "Accept": "text/event-stream",
                },
                timeout=240.0,
            ) as sse_resp:
                if sse_resp.status_code != 200:
                    body_preview = sse_resp.read().decode("utf-8", errors="replace")[:1000]
                    api_logs = _recent_api_logs_sanitized(env_file, project_a, override_a)
                    raise AssertionError(
                        f"POST /api/chat falhou com HTTP {sse_resp.status_code}: {body_preview}\n"
                        f"Logs recentes da api:\n{api_logs}"
                    )
                assert "text/event-stream" in sse_resp.headers.get("content-type", "")
                assert "content-encoding" not in {k.lower() for k in sse_resp.headers.keys()}, (
                    "Stream SSE em /api/chat não deve ser comprimido pelo proxy"
                )
                sse_events = _parse_sse_stream(sse_resp)

            # Registra tempos relativos e deltas de cada evento SSE para auditoria de streaming sem buffer
            sse_timings: list[dict[str, Any]] = []
            prev_ts = t_chat_start
            for name, payload, ts in sse_events:
                entry: dict[str, Any] = {
                    "event": name,
                    "t_rel_s": round(ts - t_chat_start, 4),
                    "delta_prev_s": round(ts - prev_ts, 4),
                }
                if name == "progress":
                    entry["stage"] = payload.get("stage")
                    entry["sequence"] = payload.get("sequence")
                elif name == "final":
                    entry["status"] = payload.get("status")
                sse_timings.append(entry)
                prev_ts = ts

            timings_record = {
                "events": sse_timings,
                "first_progress_to_final_s": None,
            }

            progress_events = [(payload, ts) for name, payload, ts in sse_events if name == "progress"]
            final_events = [(payload, ts) for name, payload, ts in sse_events if name == "final"]
            assert progress_events, f"Nenhum evento SSE 'progress' recebido no chat. Tempos: {sse_timings}"
            assert len(final_events) == 1, f"Esperado exatamente 1 evento 'final', recebidos {len(final_events)}"

            sequences = [int(ev["sequence"]) for ev, _ in progress_events]
            assert sequences == sorted(sequences) and len(set(sequences)) == len(sequences), (
                f"Sequência de eventos progress fora de ordem: {sequences}"
            )

            first_progress_ts = progress_events[0][1]
            final_payload, final_ts = final_events[0]
            sse_span = final_ts - first_progress_ts
            timings_record["first_progress_to_final_s"] = round(sse_span, 4)

            timings_json = json.dumps(timings_record, indent=2, ensure_ascii=False) + "\n"
            (tmp_path / "sse-timings.json").write_text(timings_json, encoding="utf-8")
            timings_out_env = os.environ.get("T035_SSE_TIMINGS_OUT", "").strip()
            if timings_out_env:
                Path(timings_out_env).write_text(timings_json, encoding="utf-8")

            # Falha real explícita (nunca skip silencioso) em caso de erro de provedor/402/crédito ou recusa
            if final_payload.get("status") != "ok":
                api_logs = _recent_api_logs_sanitized(env_file, project_a, override_a)
                raise AssertionError(
                    f"Turno de chat não concluiu com status='ok' (causa real preservada): {final_payload}\n"
                    f"Tempos SSE: {sse_timings}\n"
                    f"Logs recentes da api:\n{api_logs}"
                )

            assert sse_span >= _MIN_SSE_INCREMENTAL_SPAN_SECONDS, (
                f"Primeiro evento progress não chegou antes do final por margem clara "
                f"(esperado >= {_MIN_SSE_INCREMENTAL_SPAN_SECONDS:.2f}s, medido={sse_span:.4f}s; "
                f"possível buffer no proxy). Tempos SSE: {sse_timings}"
            )
            chat_turn_id = str(final_payload["chat_turn_id"])
            assert chat_turn_id
            assert final_payload["itens"], "Turno de chat deve devolver ao menos um item gerado"
            assert final_payload["fontes"], "Turno de chat deve devolver fontes citadas"
            assert document_version_id in _extract_document_version_ids(final_payload["fontes"]), (
                f"Fontes do chat não referenciam document_version_id={document_version_id}"
            )
            first_item_id = str(final_payload["itens"][0]["item_id"])

            # 6. Fontes pela linhagem através do Caddy (DEP-RUN-001)
            turn_lin = client_a.get(f"{origin_a}/api/lineage/turns/{chat_turn_id}")
            assert turn_lin.status_code == 200, f"GET /api/lineage/turns falhou ({turn_lin.status_code})"
            turn_lin_data = turn_lin.json()
            assert turn_lin_data["turn"]["chat_turn_id"] == chat_turn_id
            assert turn_lin_data["items"], "Linhagem do turno deve incluir os itens gerados"

            item_lin = client_a.get(f"{origin_a}/api/lineage/items/{first_item_id}")
            assert item_lin.status_code == 200, f"GET /api/lineage/items falhou ({item_lin.status_code})"
            assert document_version_id in _extract_document_version_ids(item_lin.json()), (
                f"Linhagem do item {first_item_id} não referencia document_version_id={document_version_id}"
            )

        # 7. Backup consistente (parar worker -> backup -> religar worker) (DEP-BKP-001)
        stop_w = run_compose(
            env_file,
            ["stop", "worker"],
            project=project_a,
            extra_files=(override_a,),
            check=False,
            timeout=120,
        )
        assert stop_w.returncode == 0, f"Falha ao parar worker antes do backup:\n{stop_w.stderr}"
        try:
            bkp = run_compose(
                env_file,
                ["run", "--rm", "-v", f"{backup_root}:/backup", "backup"],
                project=project_a,
                extra_files=(override_a,),
                profiles=("ops",),
                check=False,
                timeout=180,
            )
            assert bkp.returncode == 0, f"Backup falhou:\nSTDOUT:\n{bkp.stdout}\nSTDERR:\n{bkp.stderr}"
        finally:
            run_compose(
                env_file,
                ["start", "worker"],
                project=project_a,
                extra_files=(override_a,),
                check=False,
                timeout=60,
            )

    # Auditoria do backup cifrado com age via contêiner `backup` (USER 70:70) com /backup:ro, sem relaxar 0700/0600
    audit_backup_sh = (
        "set -euo pipefail; set -f; "
        "dirs=$(find /backup -mindepth 1 -maxdepth 1 -type d); "
        "test \"$(printf '%s\\n' \"$dirs\" | grep -c .)\" -eq 1; "
        "d=\"$dirs\"; "
        "test \"$(stat -c '%a' \"$d\")\" = '700'; "
        "test ! -e \"$d/app-postgres.dump\"; "
        "test -s \"$d/app-postgres.dump.age\" && test \"$(stat -c '%a' \"$d/app-postgres.dump.age\")\" = '600'; "
        "test -s \"$d/manifest.json\" && test \"$(stat -c '%a' \"$d/manifest.json\")\" = '600'; "
        "jq -e '.encryption == \"age\"' \"$d/manifest.json\" >/dev/null; "
        "head -c 5 \"$d/app-postgres.dump.age\" | grep -qv '^PGDMP$'; "
        "snaps=$(find \"$d/qdrant\" -type f -name '*.snapshot.age'); "
        "test -n \"$snaps\"; "
        "for f in \"$d/app-postgres.dump.age\" $snaps; do "
        "  test -s \"$f\" && test \"$(stat -c '%a' \"$f\")\" = '600'; "
        "  sha=$(sha256sum \"$f\" | awk '{print $1}'); "
        "  jq -e --arg s \"$sha\" '.files | to_entries | any(.value == $s)' \"$d/manifest.json\" >/dev/null; "
        "done; "
        "keyfile=$(mktemp /tmp/audit-age-XXXXXX); decfile=$(mktemp /tmp/audit-dec-XXXXXX); "
        "trap 'rm -f \"$keyfile\" \"$decfile\"' EXIT; "
        "chmod 0600 \"$keyfile\" \"$decfile\"; "
        "printf '%s\\n' \"$BACKUP_AGE_IDENTITY\" > \"$keyfile\"; "
        "age -d -i \"$keyfile\" -o \"$decfile\" \"$d/app-postgres.dump.age\"; "
        "test \"$(head -c 5 \"$decfile\")\" = 'PGDMP'; "
        "jq -e '(.alembic_revision | type == \"string\" and length > 0) and (.collections | type == \"array\" and length > 0)' \"$d/manifest.json\" >/dev/null; "
        "jq -c --arg name \"$(basename \"$d\")\" '{backup_name: $name, alembic_revision: .alembic_revision, collections: .collections}' \"$d/manifest.json\""
    )
    with disposable_compose_project("jornada-bkp-audit", env_file, profiles=("ops",)) as project_audit:
        audit = run_compose(
            env_file,
            [
                "run",
                "--rm",
                "--no-deps",
                "-e",
                f"BACKUP_AGE_IDENTITY={age_identity}",
                "-v",
                f"{backup_root}:/backup:ro",
                "--entrypoint",
                "sh",
                "backup",
                "-c",
                audit_backup_sh,
            ],
            project=project_audit,
            profiles=("ops",),
            check=False,
            timeout=60,
        )
    assert audit.returncode == 0, (
        f"Auditoria de backup (age + 0700/0600 + manifest.json + SHA-256) via contêiner backup falhou:\n"
        f"STDOUT:\n{audit.stdout}\nSTDERR:\n{audit.stderr}"
    )
    audit_summary = json.loads(audit.stdout.strip().splitlines()[-1])
    backup_name = str(audit_summary["backup_name"])
    assert audit_summary.get("alembic_revision"), f"alembic_revision ausente no manifesto: {audit_summary}"
    assert audit_summary.get("collections"), f"collections ausentes no manifesto: {audit_summary}"

    # =========================================================================
    # PILHA B (nova, volumes vazios): restauração do backup e comprovação
    # observável pelo Caddy de que login, documento pronto e linhagem voltam.
    # =========================================================================
    http_port_b = find_free_port()
    https_port_b = find_free_port()
    override_b = _write_caddy_ports_override(tmp_path, "override-jornada-b.yaml", http_port_b, https_port_b)

    with disposable_compose_project(
        "jornada-dst",
        env_file,
        extra_files=(override_b,),
        profiles=("ops",),
    ) as project_b:
        up_data_b = run_compose(
            env_file,
            ["up", "-d", "--wait", "app-postgres", "qdrant"],
            project=project_b,
            extra_files=(override_b,),
            check=False,
            timeout=180,
        )
        assert up_data_b.returncode == 0, (
            f"Subida de Postgres/Qdrant na pilha B falhou:\n{up_data_b.stdout}\n{up_data_b.stderr}"
        )

        restore = run_compose(
            env_file,
            [
                "run",
                "--rm",
                "-e",
                f"PGUSER={mig_user}",
                "-e",
                f"PGPASSWORD={mig_pass}",
                "-e",
                f"BACKUP_AGE_IDENTITY={age_identity}",
                "-v",
                f"{backup_root}:/backup:ro",
                "backup",
                "restaurar.sh",
                f"/backup/{backup_name}",
            ],
            project=project_b,
            extra_files=(override_b,),
            profiles=("ops",),
            check=False,
            timeout=240,
        )
        assert restore.returncode == 0, (
            f"Restauração na pilha B falhou:\nSTDOUT:\n{restore.stdout}\nSTDERR:\n{restore.stderr}"
        )

        up_all_b = run_compose(
            env_file,
            ["up", "-d", "--wait"],
            project=project_b,
            extra_files=(override_b,),
            check=False,
            timeout=480,
        )
        assert up_all_b.returncode == 0, (
            f"Subida completa da pilha B após restauração falhou:\n{up_all_b.stdout}\n{up_all_b.stderr}"
        )

        ca_cert_b = _extract_caddy_internal_ca(env_file, project_b, override_b, tmp_path / "caddy-root-b.crt")
        origin_b = f"https://localhost:{https_port_b}"

        with httpx.Client(verify=str(ca_cert_b), timeout=60.0) as client_b:
            resp_login_b = client_b.post(
                f"{origin_b}/api/auth/login",
                data={"username": user_email, "password": user_password},
                headers={"Origin": origin_b},
            )
            assert resp_login_b.status_code == 200, (
                f"Login após restauração falhou ({resp_login_b.status_code}): {resp_login_b.text}"
            )
            _assert_host_session_cookie(resp_login_b.headers.get_list("set-cookie"))

            docs_b = client_b.get(f"{origin_b}/api/documents")
            assert docs_b.status_code == 200, f"GET /api/documents na pilha B falhou ({docs_b.status_code})"
            restored_docs = docs_b.json().get("documentos", [])
            matching_docs = [d for d in restored_docs if str(d.get("pedido_id")) == pedido_id]
            assert matching_docs, f"Documento {pedido_id} não encontrado após restauração: {restored_docs}"
            assert matching_docs[0]["estado"] == "pronto"
            assert matching_docs[0]["document_version_id"] == document_version_id

            turn_b = client_b.get(f"{origin_b}/api/lineage/turns/{chat_turn_id}")
            assert turn_b.status_code == 200, (
                f"GET /api/lineage/turns/{chat_turn_id} na pilha B falhou ({turn_b.status_code})"
            )
            assert turn_b.json()["turn"]["chat_turn_id"] == chat_turn_id

            item_b = client_b.get(f"{origin_b}/api/lineage/items/{first_item_id}")
            assert item_b.status_code == 200, (
                f"GET /api/lineage/items/{first_item_id} na pilha B falhou ({item_b.status_code})"
            )
            assert document_version_id in _extract_document_version_ids(item_b.json()), (
                f"Linhagem do item {first_item_id} após restauração não referencia {document_version_id}"
            )
