"""Serviço único de migração e verificação de privilégios (DEP-TOP-001, DEP-BD-001, ADR-0020)."""

from __future__ import annotations

import os
from pathlib import Path
import sys

from alembic.config import Config
from alembic.script import ScriptDirectory
import psycopg
from psycopg import sql
from sqlalchemy import create_engine
import training_lineage
from training_lineage.config import database_url
from training_lineage.migration import migrate

GRANTS_PATH = Path(__file__).resolve().parents[1] / "postgres" / "grants.sql"

ALLOWED_FUNCTIONS = frozenset(
    {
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
    }
)


def _code_alembic_head() -> str:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(training_lineage.__file__).with_name("migrations")))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    if not head:
        raise RuntimeError("Cabeça do Alembic não encontrada no código")
    return str(head)


def _split_sql_statements(raw_sql: str) -> list[str]:
    cleaned_lines = [
        line for line in raw_sql.splitlines() if not line.strip().startswith("--")
    ]
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


def _apply_grants_and_verify(conn: psycopg.Connection, app_user: str, expected_head: str) -> None:
    statements = _split_sql_statements(GRANTS_PATH.read_text(encoding="utf-8"))
    app_ident = sql.Identifier(app_user)

    with conn.transaction():
        with conn.cursor() as cur:
            for stmt in statements:
                if "{app_role}" in stmt:
                    cur.execute(sql.SQL(stmt).format(app_role=app_ident))
                else:
                    cur.execute(stmt)

    with conn.cursor() as cur:
        # 1. Cabeça do Alembic igual à do código
        cur.execute("SELECT version_num FROM alembic_version")
        rows = cur.fetchall()
        if len(rows) != 1 or rows[0][0] != expected_head:
            raise RuntimeError(f"Revisão do Alembic divergente: esperado {expected_head}, obtido {rows}")

        # 2. Papel de execução sem objeto próprio
        cur.execute(
            """
            SELECT count(*) FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_roles r ON r.oid = c.relowner
            WHERE n.nspname = 'public' AND r.rolname = %s
            """,
            (app_user,),
        )
        if cur.fetchone()[0] != 0:
            raise RuntimeError("Papel de execução possui objetos no esquema public")

        # 3. Sem TRUNCATE, TRIGGER ou REFERENCES em tabelas de public
        cur.execute(
            """
            SELECT table_name, privilege_type
            FROM information_schema.role_table_grants
            WHERE grantee = %s AND table_schema = 'public'
              AND privilege_type IN ('TRUNCATE', 'TRIGGER', 'REFERENCES')
            """,
            (app_user,),
        )
        forbidden_table_privs = cur.fetchall()
        if forbidden_table_privs:
            raise RuntimeError(f"Privilégios proibidos encontrados: {forbidden_table_privs}")

        # 4. Sem CREATE em public e sem TEMPORARY no banco
        cur.execute("SELECT has_schema_privilege(%s, 'public', 'CREATE')", (app_user,))
        if cur.fetchone()[0]:
            raise RuntimeError("Papel de execução tem CREATE no esquema public")

        cur.execute("SELECT has_database_privilege(%s, current_database(), 'TEMP')", (app_user,))
        if cur.fetchone()[0]:
            raise RuntimeError("Papel de execução tem TEMPORARY no banco")

        # 5. Toda tabela de public coberta pela matriz (ao menos SELECT)
        cur.execute(
            """
            SELECT c.relname
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind IN ('r', 'p')
              AND NOT has_table_privilege(%s, c.oid, 'SELECT')
            """,
            (app_user,),
        )
        uncovered = [r[0] for r in cur.fetchall()]
        if uncovered:
            raise RuntimeError(f"Tabelas em public sem decisão na matriz de grants: {uncovered}")

        # 6. EXECUTE apenas nas funções autorizadas da ADR-0020
        cur.execute(
            """
            SELECT p.proname
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public'
              AND has_function_privilege(%s, p.oid, 'EXECUTE')
            """,
            (app_user,),
        )
        granted_funcs = {r[0] for r in cur.fetchall()}
        extra_funcs = granted_funcs - ALLOWED_FUNCTIONS
        missing_funcs = ALLOWED_FUNCTIONS - granted_funcs
        if extra_funcs or missing_funcs:
            raise RuntimeError(
                f"Conjunto de funções EXECUTE divergente (extras={sorted(extra_funcs)}, ausentes={sorted(missing_funcs)})"
            )


def main() -> int:
    app_user = os.environ.get("APP_POSTGRES_APP_USER", "").strip()
    if not app_user:
        print("ERRO: defina APP_POSTGRES_APP_USER", file=sys.stderr)
        return 1

    expected_head = _code_alembic_head()
    sa_url = database_url(env_file="/nonexistent-env-file")
    engine = create_engine(
        sa_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 10, "options": "-c timezone=UTC"},
    )
    try:
        migrate(engine, "head")
    finally:
        engine.dispose()

    with psycopg.connect(
        host=sa_url.host,
        port=sa_url.port or 5432,
        dbname=sa_url.database,
        user=sa_url.username,
        password=sa_url.password,
        connect_timeout=10,
        options="-c timezone=UTC",
    ) as conn:
        _apply_grants_and_verify(conn, app_user, expected_head)

    print(f"migrate OK: alembic={expected_head}, grants verificados para papel de execução")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"migrate FALHOU: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
