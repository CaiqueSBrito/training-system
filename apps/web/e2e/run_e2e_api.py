"""Sobe a apps/api real com banco Postgres descartável para os testes E2E da apps/web.

Reutiliza as variáveis de teste definidas em apps/api/tests/conftest.py e
apps/api/tests/api_auth_support.py, mantendo o banco principal intacto e
removendo o banco temporário ao encerrar.
"""

from __future__ import annotations

import os
import signal
import sys
from uuid import uuid4

from sqlalchemy import create_engine, text
import uvicorn
from training_api.app import create_app
from training_api.config import ApiSettings
from training_lineage import create_lineage_engine, migrate


def main() -> None:
    port = int(os.environ.get("E2E_API_PORT", "18000"))
    admin = create_lineage_engine()
    db_name = f"test_web_e2e_{uuid4().hex}"

    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{db_name}" TEMPLATE template0'))

    engine = create_engine(admin.url.set(database=db_name), hide_parameters=True)
    try:
        migrate(engine, "head")
        db_url = engine.url
        engine.dispose()

        settings = ApiSettings(
            database_url=db_url,
            attempt_key_secret=os.environ.get("API_ATTEMPT_KEY_SECRET", "segredo-e2e-descartavel-t030"),
            cookie_secure=True,
            session_lifetime_seconds=3600,
            password_min_length=12,
            login_max_failures_per_account=3,
            login_max_failures_per_origin=30,
            login_window_seconds=900,
            register_max_per_origin=30,
            register_window_seconds=3600,
        )
        app = create_app(settings)

        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            proxy_headers=True,
            forwarded_allow_ips="127.0.0.1",
            log_level="warning",
        )
        server = uvicorn.Server(config)

        def handle_signal(_signum: int, _frame: object) -> None:
            server.should_exit = True

        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)

        server.run()
    finally:
        engine.dispose()
        try:
            with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
        finally:
            admin.dispose()


if __name__ == "__main__":
    main()
    sys.exit(0)
