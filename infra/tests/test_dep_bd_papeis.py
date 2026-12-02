"""Verificações de DEP-BD-001 — papéis separados no Postgres e sonda SQL de privilégios."""

from __future__ import annotations

from pathlib import Path
import re

import pytest

from conftest import (
    MIGRATE_SCRIPT,
    POSTGRES_GRANTS_SQL,
    POSTGRES_INITDB_SCRIPT,
    REPO_ROOT,
    disposable_compose_project,
    ensure_api_image_built,
    run_compose,
    sample_prod_env,
    write_env_file,
)

EXPECTED_PROCRASTINATE_FUNCTIONS = (
    "procrastinate_defer_jobs_v2",
    "procrastinate_defer_periodic_job_v3",
    "procrastinate_fetch_job_v2",
    "procrastinate_finish_job_v1",
    "procrastinate_retry_job_v2",
    "procrastinate_cancel_job_v1",
    "procrastinate_register_worker_v1",
    "procrastinate_unregister_worker_v1",
    "procrastinate_update_heartbeat_v1",
    "procrastinate_prune_stalled_workers_v1",
)


def test_artefatos_papeis_e_grants_existem() -> None:
    """DEP-BD-001: scripts de initdb, matriz de grants e migrar.py existem e não concedem privilégios proibidos."""
    for artifact in (POSTGRES_INITDB_SCRIPT, POSTGRES_GRANTS_SQL, MIGRATE_SCRIPT):
        assert artifact.is_file(), f"Artefato ausente: {artifact.relative_to(REPO_ROOT)}"

    grants = POSTGRES_GRANTS_SQL.read_text(encoding="utf-8")
    assert re.search(r"REVOKE\s+EXECUTE\s+ON\s+ALL\s+FUNCTIONS\s+IN\s+SCHEMA\s+public\s+FROM\s+PUBLIC", grants, re.I), (
        "grants.sql deve revogar EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC"
    )
    for forbidden in (r"\bGRANT\s+ALL\b", r"\bGRANT\b[^;]*\bTRUNCATE\b", r"\bGRANT\b[^;]*\bTRIGGER\b", r"\bGRANT\b[^;]*\bREFERENCES\b"):
        assert not re.search(forbidden, grants, re.I), f"grants.sql contém concessão proibida ({forbidden})"

    for fn in EXPECTED_PROCRASTINATE_FUNCTIONS:
        assert fn in grants, f"Função da ADR-0020 ausente em grants.sql: {fn}"


def _exec_psql(
    project: str,
    env_file: Path,
    *,
    user: str,
    password: str,
    database: str,
    sql: str,
) -> tuple[int, str, str]:
    proc = run_compose(
        env_file,
        [
            "exec",
            "-T",
            "-e",
            f"PGPASSWORD={password}",
            "app-postgres",
            "psql",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-v",
            "VERBOSITY=verbose",
            "-U",
            user,
            "-d",
            database,
            "-tAc",
            sql,
        ],
        project=project,
        check=False,
        timeout=30,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


@pytest.mark.stack
def test_papel_execucao_bloqueia_ddl_truncate_disable_trigger_e_executa_dml_legitimo(
    tmp_path: Path,
) -> None:
    """DEP-BD-001: sonda SQL real contra a pilha após migrate valida negação 42501 e operações legítimas."""
    ensure_api_image_built(tmp_path)
    env = sample_prod_env()
    env_file = write_env_file(tmp_path, env)
    db = env["APP_POSTGRES_DB"]
    app_user = env["APP_POSTGRES_APP_USER"]
    app_pass = env["APP_POSTGRES_APP_PASSWORD"]
    mig_user = env["APP_POSTGRES_MIGRATOR_USER"]
    mig_pass = env["APP_POSTGRES_MIGRATOR_PASSWORD"]

    with disposable_compose_project("dep-bd-papeis", env_file) as project:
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
        assert mig.returncode == 0, f"migrate falhou:\nSTDOUT:\n{mig.stdout}\nSTDERR:\n{mig.stderr}"

        # 1. Sondas negativas como papel de execução (todas devem falhar com SQLSTATE 42501)
        forbidden_probes = {
            "DISABLE TRIGGER": "ALTER TABLE document_request DISABLE TRIGGER ALL;",
            "DROP TABLE": "DROP TABLE document_request;",
            "TRUNCATE": "TRUNCATE TABLE document_request;",
            "CREATE TABLE": "CREATE TABLE public.invasor_t033 (id int);",
            "CREATE TEMP TABLE": "CREATE TEMP TABLE invasor_temp_t033 (id int);",
            "SET session_replication_role": "SET session_replication_role = replica;",
            "CREATE TRIGGER": (
                "CREATE TRIGGER invasor_trg BEFORE INSERT ON document_request "
                "FOR EACH ROW EXECUTE FUNCTION procrastinate_trigger_function_status_events_insert_v1();"
            ),
            "EXECUTE trigger function": "SELECT procrastinate_trigger_function_status_events_insert_v1();",
            "DELETE document_request": "DELETE FROM document_request WHERE false;",
            "DELETE document_version": "DELETE FROM document_version WHERE false;",
            "UPDATE append-only chat_turn": "UPDATE chat_turn SET session_id = 'x' WHERE false;",
        }
        for label, sql in forbidden_probes.items():
            rc, out, err = _exec_psql(
                project, env_file, user=app_user, password=app_pass, database=db, sql=sql
            )
            assert rc != 0, f"Sonda proibida '{label}' deveria falhar mas passou (out={out!r})"
            assert "42501" in err, f"Sonda '{label}' não retornou SQLSTATE 42501:\n{err}"

        # 2. Auditoria de metadados dos papéis (como migrador)
        rc, role_flags, err = _exec_psql(
            project,
            env_file,
            user=mig_user,
            password=mig_pass,
            database=db,
            sql=(
                "SELECT rolsuper || ',' || rolcreatedb || ',' || rolcreaterole || ',' || "
                "rolreplication || ',' || rolbypassrls || ',' || rolinherit "
                f"FROM pg_roles WHERE rolname = '{app_user}'"
            ),
        )
        assert rc == 0, f"Falha ao inspecionar pg_roles: {err}"
        assert role_flags == "false,false,false,false,false,false", f"Atributos inesperados do papel de execução: {role_flags}"

        rc, owned_count, err = _exec_psql(
            project,
            env_file,
            user=mig_user,
            password=mig_pass,
            database=db,
            sql=(
                "SELECT count(*) FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_roles r ON r.oid = c.relowner "
                f"WHERE n.nspname = 'public' AND r.rolname = '{app_user}'"
            ),
        )
        assert rc == 0 and int(owned_count) == 0, f"Papel de execução não pode possuir objetos: count={owned_count} err={err}"

        rc, bad_privs, err = _exec_psql(
            project,
            env_file,
            user=mig_user,
            password=mig_pass,
            database=db,
            sql=(
                "SELECT count(*) FROM information_schema.role_table_grants "
                f"WHERE grantee = '{app_user}' AND table_schema = 'public' "
                "AND privilege_type IN ('TRUNCATE', 'TRIGGER', 'REFERENCES')"
            ),
        )
        assert rc == 0 and int(bad_privs) == 0, f"Privilégios proibidos encontrados: count={bad_privs} err={err}"

        # 3. Sondas positivas como papel de execução (operações legítimas da API e do worker)
        rc, head, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql="SELECT version_num FROM alembic_version;",
        )
        assert rc == 0 and head, f"Papel de execução não conseguiu ler alembic_version: {err}"

        rc, worker_id, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql="SELECT procrastinate_register_worker_v1();",
        )
        assert rc == 0 and worker_id.isdigit(), f"procrastinate_register_worker_v1 falhou: {err}"

        rc, _, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql=f"SELECT procrastinate_unregister_worker_v1({int(worker_id)});",
        )
        assert rc == 0, f"procrastinate_unregister_worker_v1 falhou: {err}"

        rc, email_out, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql=(
                "INSERT INTO app_user (id, email, hashed_password) VALUES ("
                "'99999999-9999-9999-9999-999999999999', 'sonda@example.invalid', "
                "'$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA') RETURNING email;"
            ),
        )
        assert rc == 0 and email_out == "sonda@example.invalid", f"INSERT legítimo em app_user falhou: {err}"

        # 4. Imutabilidade real em document_version e chunk: FOR UPDATE permitido, UPDATE de conteúdo recusado pelo gatilho (23514)
        rc, locked_id, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql=(
                "BEGIN; "
                "INSERT INTO document_version (document_version_id, document_id, owner_id, sha256, parser_version, created_at) "
                "VALUES ('dv-sonda-001', 'doc-sonda-001', '99999999-9999-9999-9999-999999999999', repeat('b', 64), 'docling-sonda', now()); "
                "INSERT INTO chunk (chunk_id, document_version_id, chunker_version, page, section_path, start_offset, end_offset, text, injection_flagged, injection_reason) "
                "VALUES ('chk-sonda-001', 'dv-sonda-001', 'chunker-sonda', 1, ARRAY['Secao 1'], 0, 20, 'Texto de sonda real.', false, NULL); "
                "SELECT document_version_id FROM document_version WHERE document_version_id = 'dv-sonda-001' FOR UPDATE; "
                "SELECT chunk_id FROM chunk WHERE chunk_id = 'chk-sonda-001' FOR UPDATE; "
                "COMMIT;"
            ),
        )
        assert rc == 0 and "dv-sonda-001" in locked_id and "chk-sonda-001" in locked_id, (
            f"INSERT + FOR UPDATE em document_version/chunk falhou: {err}"
        )

        rc, out, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql="UPDATE document_version SET parser_version = 'mutado' WHERE document_version_id = 'dv-sonda-001';",
        )
        assert rc != 0, f"UPDATE de conteúdo em document_version deveria ser recusado pelo gatilho (out={out!r})"
        assert "23514" in err and "42501" not in err, (
            f"Esperado erro do gatilho de imutabilidade (23514) em document_version:\n{err}"
        )

        rc, out, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql="UPDATE chunk SET text = 'Texto mutado.' WHERE chunk_id = 'chk-sonda-001';",
        )
        assert rc != 0, f"UPDATE de conteúdo em chunk deveria ser recusado pelo gatilho (out={out!r})"
        assert "23514" in err and "42501" not in err, (
            f"Esperado erro do gatilho de imutabilidade (23514) em chunk:\n{err}"
        )

        # 5. Upsert ON CONFLICT DO UPDATE em chat_continuation funciona como papel de execução
        rc, cont_state, err = _exec_psql(
            project,
            env_file,
            user=app_user,
            password=app_pass,
            database=db,
            sql=(
                "BEGIN; "
                "INSERT INTO chat_turn (chat_turn_id, owner_id, session_id, trace_id, record, response) VALUES ("
                "'turn-sonda-001', '99999999-9999-9999-9999-999999999999', 'sess-sonda-001', 'trace-sonda-001', "
                "'{\"chat_turn_id\":\"turn-sonda-001\",\"user_id\":\"99999999-9999-9999-9999-999999999999\","
                "\"session_id\":\"sess-sonda-001\",\"trace_id\":\"trace-sonda-001\",\"status\":\"ok\","
                "\"created_at\":\"2026-12-01T00:00:00Z\"}'::jsonb, "
                "'{\"chat_turn_id\":\"turn-sonda-001\",\"trace_id\":\"trace-sonda-001\",\"status\":\"ok\"}'::jsonb); "
                "INSERT INTO chat_continuation (owner_id, session_id, chat_turn_id, state) VALUES ("
                "'99999999-9999-9999-9999-999999999999', 'sess-sonda-001', 'turn-sonda-001', '{\"step\":1}'::jsonb) "
                "ON CONFLICT (owner_id, session_id) DO UPDATE SET chat_turn_id = EXCLUDED.chat_turn_id, state = EXCLUDED.state; "
                "INSERT INTO chat_continuation (owner_id, session_id, chat_turn_id, state) VALUES ("
                "'99999999-9999-9999-9999-999999999999', 'sess-sonda-001', 'turn-sonda-001', '{\"step\":2}'::jsonb) "
                "ON CONFLICT (owner_id, session_id) DO UPDATE SET chat_turn_id = EXCLUDED.chat_turn_id, state = EXCLUDED.state "
                "RETURNING state->>'step'; "
                "COMMIT;"
            ),
        )
        assert rc == 0 and "2" in cont_state.splitlines(), (
            f"Upsert ON CONFLICT DO UPDATE em chat_continuation falhou: out={cont_state!r} err={err}"
        )
