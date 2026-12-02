"""Verificações de DEP-BKP-001 — backup do Postgres + Qdrant e restauração em pilha nova."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from conftest import (
    BACKUP_SCRIPT,
    REPO_ROOT,
    RESTORE_SCRIPT,
    disposable_compose_project,
    ensure_api_image_built,
    resolve_compose_config,
    run_compose,
    sample_prod_env,
    write_env_file,
)

_SEED_POSTGRES_SQL = """
BEGIN;
INSERT INTO app_user (id, email, hashed_password, is_active, is_verified)
VALUES (
    '11111111-1111-1111-1111-111111111111',
    'backup.teste@example.invalid',
    '$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHRzYWx0$aGFzaGhhc2hoYXNo',
    true,
    true
);

INSERT INTO document_version (document_version_id, document_id, owner_id, sha256, parser_version, created_at)
VALUES (
    'dv-bkp-001',
    'doc-bkp-001',
    '11111111-1111-1111-1111-111111111111',
    repeat('a', 64),
    'docling-t033',
    now()
);

INSERT INTO chunk (chunk_id, document_version_id, chunker_version, page, section_path, start_offset, end_offset, text, injection_flagged, injection_reason)
VALUES (
    'chk-bkp-001',
    'dv-bkp-001',
    'chunker-t033',
    1,
    ARRAY['Capitulo 1'],
    0,
    38,
    'A membrana celular delimita a celula.',
    false,
    NULL
);

INSERT INTO document_request (request_id, owner_id, filename, format, size_bytes, sha256, state, job_id)
VALUES (
    '22222222-2222-2222-2222-222222222222',
    '11111111-1111-1111-1111-111111111111',
    'biologia.md',
    'markdown',
    octet_length(convert_to('conteudo de teste', 'UTF8')),
    encode(sha256(convert_to('conteudo de teste', 'UTF8')), 'hex'),
    'pendente',
    1
);

INSERT INTO document_request_content (request_id, content)
VALUES (
    '22222222-2222-2222-2222-222222222222',
    convert_to('conteudo de teste', 'UTF8')
);

UPDATE document_request
SET state = 'processando', attempt = 1
WHERE request_id = '22222222-2222-2222-2222-222222222222';

DELETE FROM document_request_content
WHERE request_id = '22222222-2222-2222-2222-222222222222';

UPDATE document_request
SET state = 'pronto', document_version_id = 'dv-bkp-001', finished_at = clock_timestamp()
WHERE request_id = '22222222-2222-2222-2222-222222222222';

INSERT INTO chat_turn (chat_turn_id, owner_id, session_id, trace_id, record, response)
VALUES (
    'turn-bkp-001',
    '11111111-1111-1111-1111-111111111111',
    'sess-bkp-001',
    'trace-bkp-001',
    '{"chat_turn_id":"turn-bkp-001","user_id":"11111111-1111-1111-1111-111111111111","session_id":"sess-bkp-001","trace_id":"trace-bkp-001","status":"ok","created_at":"2026-12-01T00:00:00Z"}'::jsonb,
    '{"chat_turn_id":"turn-bkp-001","trace_id":"trace-bkp-001","status":"ok"}'::jsonb
);
COMMIT;
"""

_SEED_QDRANT_PY = r"""
import json, os, urllib.parse, urllib.request

API_KEY = os.environ["QDRANT_API_KEY"]
COL = urllib.parse.quote("gemini-embedding-2@3072@fmt-v1", safe="")

def req(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"api-key": API_KEY}
    if data:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(
        f"http://qdrant:6333{path}",
        data=data,
        method=method,
        headers=headers,
    )
    with urllib.request.urlopen(r, timeout=15) as resp:
        assert resp.status in (200, 201), resp.status
        return json.loads(resp.read().decode())

req("PUT", f"/collections/{COL}", {"vectors": {"size": 4, "distance": "Cosine"}})
req(
    "PUT",
    f"/collections/{COL}/points?wait=true",
    {"points": [{"id": 1, "vector": [0.1, 0.2, 0.3, 0.4], "payload": {"chunk_id": "chk-bkp-001"}}]},
)
print("QDRANT_SEEDED")
"""

_CHECK_QDRANT_PY = r"""
import json, os, urllib.parse, urllib.request

COL = urllib.parse.quote("gemini-embedding-2@3072@fmt-v1", safe="")
req = urllib.request.Request(
    f"http://qdrant:6333/collections/{COL}/points/1",
    headers={"api-key": os.environ["QDRANT_API_KEY"]},
)
with urllib.request.urlopen(req, timeout=15) as resp:
    assert resp.status == 200, resp.status
    body = json.loads(resp.read().decode())
    assert body["result"]["payload"]["chunk_id"] == "chk-bkp-001", body
print("QDRANT_RESTORED_OK")
"""


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def test_scripts_backup_e_restaurar_existem_e_backup_nao_monta_docker_sock(tmp_path: Path) -> None:
    """DEP-BKP-001: scripts de backup e restauração existem executáveis e o serviço backup não monta docker.sock."""
    for script in (BACKUP_SCRIPT, RESTORE_SCRIPT):
        assert script.is_file(), f"Script ausente: {script.relative_to(REPO_ROOT)}"
        assert os.access(script, os.X_OK), f"Script sem permissão de execução (+x): {script.relative_to(REPO_ROOT)}"

    resolved = resolve_compose_config(tmp_path, profiles=("ops",))
    backup_vols = resolved["services"]["backup"].get("volumes") or []
    for vol in backup_vols:
        assert "docker.sock" not in str(vol), f"Serviço backup não pode montar o socket do Docker: {vol}"


@pytest.mark.stack
def test_backup_gera_manifesto_e_restauracao_em_pilha_nova_devolve_dados(tmp_path: Path) -> None:
    """DEP-BKP-001: gera artefatos de backup (Postgres + Qdrant + manifest.json) e restaura numa pilha vazia nova."""
    ensure_api_image_built(tmp_path)
    backup_root = tmp_path / "backups"
    backup_root.mkdir(mode=0o777)
    os.chmod(backup_root, 0o777)

    env = sample_prod_env(BACKUP_HOST_DIR=str(backup_root))
    env_file = write_env_file(tmp_path, env)

    build_bkp = run_compose(env_file, ["build", "backup"], profiles=("ops",), check=False, timeout=600)
    assert build_bkp.returncode == 0, f"Build de backup falhou:\n{build_bkp.stdout}\n{build_bkp.stderr}"

    # Gera par de chaves age efêmero para esta prova (pública no backup; privada só na decifragem/restauração)
    with disposable_compose_project("dep-bkp-keygen", env_file, profiles=("ops",)) as project_kg:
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
    assert age_recipient.startswith("age1") and age_identity.startswith("AGE-SECRET-KEY-1")

    env = sample_prod_env(BACKUP_HOST_DIR=str(backup_root), BACKUP_AGE_RECIPIENT=age_recipient)
    env_file = write_env_file(tmp_path, env)

    db = env["APP_POSTGRES_DB"]
    app_user = env["APP_POSTGRES_APP_USER"]
    app_pass = env["APP_POSTGRES_APP_PASSWORD"]
    mig_user = env["APP_POSTGRES_MIGRATOR_USER"]
    mig_pass = env["APP_POSTGRES_MIGRATOR_PASSWORD"]
    qdrant_key = env["QDRANT_API_KEY"]

    # --- Pilha A: popula conta, documento pronto, turno de chat e ponto no Qdrant, depois faz backup ---
    with disposable_compose_project("dep-bkp-src", env_file, profiles=("ops",)) as project_a:
        up_a = run_compose(
            env_file,
            ["up", "-d", "--wait", "app-postgres", "qdrant"],
            project=project_a,
            check=False,
            timeout=180,
        )
        assert up_a.returncode == 0, f"Subida da pilha A falhou:\n{up_a.stdout}\n{up_a.stderr}"

        mig_a = run_compose(
            env_file,
            ["run", "--rm", "--no-deps", "migrate"],
            project=project_a,
            check=False,
            timeout=180,
        )
        assert mig_a.returncode == 0, f"migrate da pilha A falhou:\n{mig_a.stdout}\n{mig_a.stderr}"

        seed_pg = run_compose(
            env_file,
            [
                "exec",
                "-T",
                "-e",
                f"PGPASSWORD={app_pass}",
                "app-postgres",
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                app_user,
                "-d",
                db,
                "-c",
                _SEED_POSTGRES_SQL,
            ],
            project=project_a,
            check=False,
            timeout=60,
        )
        assert seed_pg.returncode == 0, f"Seed Postgres falhou:\n{seed_pg.stdout}\n{seed_pg.stderr}"

        seed_qd = run_compose(
            env_file,
            [
                "run",
                "--rm",
                "--no-deps",
                "-e",
                f"QDRANT_API_KEY={qdrant_key}",
                "--entrypoint",
                "python",
                "migrate",
                "-c",
                _SEED_QDRANT_PY,
            ],
            project=project_a,
            check=False,
            timeout=60,
        )
        assert seed_qd.returncode == 0 and "QDRANT_SEEDED" in seed_qd.stdout, (
            f"Seed Qdrant falhou:\n{seed_qd.stdout}\n{seed_qd.stderr}"
        )

        bkp = run_compose(
            env_file,
            ["run", "--rm", "-v", f"{backup_root}:/backup", "backup"],
            project=project_a,
            profiles=("ops",),
            check=False,
            timeout=180,
        )
        assert bkp.returncode == 0, f"Serviço backup falhou:\nSTDOUT:\n{bkp.stdout}\nSTDERR:\n{bkp.stderr}"

    # Pilha A já foi destruída (`down -v`); confere artefatos cifrados, modos 0700/0600, SHA-256 e decifragem sob USER 70:70 (:ro)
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
        "basename \"$d\""
    )
    with disposable_compose_project("dep-bkp-audit", env_file, profiles=("ops",)) as project_audit:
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
    assert audit.returncode == 0, f"Auditoria de backup (age + 0700/0600 + SHA-256) falhou:\nSTDOUT:\n{audit.stdout}\nSTDERR:\n{audit.stderr}"
    backup_dir_name = audit.stdout.strip().splitlines()[-1]

    # --- Pilha B: nova e vazia; restaura via serviço backup (`restaurar.sh`) + `migrate` e confere os dados ---
    with disposable_compose_project("dep-bkp-dst", env_file, profiles=("ops",)) as project_b:
        up_b = run_compose(
            env_file,
            ["up", "-d", "--wait", "app-postgres", "qdrant"],
            project=project_b,
            check=False,
            timeout=180,
        )
        assert up_b.returncode == 0, f"Subida da pilha B falhou:\n{up_b.stdout}\n{up_b.stderr}"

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
                f"/backup/{backup_dir_name}",
            ],
            project=project_b,
            profiles=("ops",),
            check=False,
            timeout=240,
        )
        assert restore.returncode == 0, (
            f"Restauração falhou (exit {restore.returncode}):\nSTDOUT:\n{restore.stdout}\nSTDERR:\n{restore.stderr}"
        )

        mig_b = run_compose(
            env_file,
            ["run", "--rm", "--no-deps", "migrate"],
            project=project_b,
            check=False,
            timeout=180,
        )
        assert mig_b.returncode == 0, f"migrate pós-restauração falhou:\n{mig_b.stdout}\n{mig_b.stderr}"

        # Confere conta, documento pronto e linhagem do turno como papel de execução
        verify_pg = run_compose(
            env_file,
            [
                "exec",
                "-T",
                "-e",
                f"PGPASSWORD={app_pass}",
                "app-postgres",
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                app_user,
                "-d",
                db,
                "-tAc",
                (
                    "SELECT (SELECT email FROM app_user WHERE id = '11111111-1111-1111-1111-111111111111') "
                    "|| '|' || (SELECT state FROM document_request WHERE request_id = '22222222-2222-2222-2222-222222222222') "
                    "|| '|' || (SELECT chat_turn_id FROM chat_turn WHERE chat_turn_id = 'turn-bkp-001')"
                ),
            ],
            project=project_b,
            check=False,
            timeout=30,
        )
        assert verify_pg.returncode == 0, f"Consulta pós-restauração falhou: {verify_pg.stderr}"
        assert verify_pg.stdout.strip() == "backup.teste@example.invalid|pronto|turn-bkp-001"

        # Confere Qdrant restaurado
        verify_qd = run_compose(
            env_file,
            [
                "run",
                "--rm",
                "--no-deps",
                "-e",
                f"QDRANT_API_KEY={qdrant_key}",
                "--entrypoint",
                "python",
                "migrate",
                "-c",
                _CHECK_QDRANT_PY,
            ],
            project=project_b,
            check=False,
            timeout=60,
        )
        assert verify_qd.returncode == 0 and "QDRANT_RESTORED_OK" in verify_qd.stdout, (
            f"Qdrant pós-restauração falhou:\n{verify_qd.stdout}\n{verify_qd.stderr}"
        )

        # Confere que os grants continuam aplicados após restauração (DROP TABLE recusado com 42501)
        drop_probe = run_compose(
            env_file,
            [
                "exec",
                "-T",
                "-e",
                f"PGPASSWORD={app_pass}",
                "app-postgres",
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "-v",
                "VERBOSITY=verbose",
                "-U",
                app_user,
                "-d",
                db,
                "-c",
                "DROP TABLE document_request;",
            ],
            project=project_b,
            check=False,
            timeout=30,
        )
        assert drop_probe.returncode != 0 and "42501" in drop_probe.stderr
