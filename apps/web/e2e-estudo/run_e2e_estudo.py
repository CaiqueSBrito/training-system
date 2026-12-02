"""Sobe apps/api real + apps/worker real com Postgres e Qdrant descartáveis para E2E da T-031.

Usa modelos reais quando GEMINI_API_KEY está presente no .env (e E2E_MODEL_MODE != "doubles");
caso contrário, ativa o modo de dublês determinísticos restrito a este roteiro de teste,
mantendo API, autenticação, CSRF, fila Procrastinate, worker, Postgres e Qdrant reais.
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.request import urlopen
from uuid import uuid4

from sqlalchemy import create_engine, text
import uvicorn
from training_api.app import create_app
from training_api.config import ApiSettings
from training_lineage import create_lineage_engine, migrate
from training_llm import ModelSettings, read_settings


class _DeterministicChatModels:
    """Dublê de fronteira de modelo usado somente quando GEMINI_API_KEY está ausente."""

    def __init__(self) -> None:
        self.settings = SimpleNamespace(max_input_chars=8000, max_items=20)

    def metadata(self):
        from training_generation import GenerationMetadata

        return GenerationMetadata(
            models={s: "e2e-test-model" for s in ("E2", "E3", "E4", "E8", "E10")},
            prompt_versions={
                p: "e2e-v1"
                for p in (
                    "input_judge",
                    "classifier",
                    "pedagogue",
                    "generation",
                    "output_judge",
                    "output_rubric",
                )
            },
            prompt_source="offline",
        )

    async def input_verdict(self, prompt: str):
        from training_contracts import InputVerdict

        return InputVerdict(malicioso=False, motivo="e2e test double")

    async def classify(self, prompt: str):
        from training_contracts import Classification

        lower = prompt.lower()
        intencao = "gerar_questionario" if "quest" in lower else "gerar_flashcards"
        return Classification(intencao=intencao, modo="consulta")

    async def plan(self, *args):
        from training_contracts import SearchPlan

        return SearchPlan(
            objetivos=["Membrana celular"],
            bloom_level="compreender",
            consultas=["membrana celular"],
        )

    async def generate(self, prompt, classification, plan, context, count, *args, **kwargs):
        from training_contracts import RawGenerationOutput

        chunk = context.chunks[0]
        evidence = chunk.text.splitlines()[0][:120]
        if classification.intencao == "gerar_questionario":
            return RawGenerationOutput(
                itens=[
                    dict(
                        tipo="question",
                        stem="Qual estrutura forma a base da membrana celular?",
                        options=[
                            "Parede de celulose rígida",
                            "Bicamada de fosfolipídios",
                            "Rede exclusiva de ácidos nucleicos",
                        ],
                        correct_index=1,
                        explanation="A membrana celular tem como base uma bicamada de fosfolipídios.",
                        bloom_level="compreender",
                        citations=[dict(chunk_ref=chunk.ref, evidence=evidence)],
                    )
                ]
            )
        return RawGenerationOutput(
            itens=[
                dict(
                    tipo="flashcard",
                    front="Qual é a função principal da membrana celular?",
                    back=chunk.text,
                    bloom_level="compreender",
                    citations=[dict(chunk_ref=chunk.ref, evidence=evidence)],
                )
            ]
        )

    async def judge(self, items, context):
        from training_contracts import OutputJudgeResult

        return OutputJudgeResult(
            vereditos=[
                dict(item_index=i, fundamentado=True, conforme_rubrica=True)
                for i in range(len(items))
            ]
        )

    def embed_document(self, *args):
        return [1.0] + [0.0] * 3071

    def embed_query(self, *args):
        return [1.0] + [0.0] * 3071


class _DeterministicReranker:
    cutoff = 0.5

    def score(self, queries, chunks):
        return [0.99] * len(chunks)


def _start_qdrant(container_name: str) -> str:
    subprocess.run(
        [
            "docker",
            "run",
            "--pull=never",
            "--rm",
            "-d",
            "--name",
            container_name,
            "-p",
            "127.0.0.1::6333",
            "-e",
            "QDRANT__TELEMETRY_DISABLED=true",
            "qdrant/qdrant:v1.20.2",
        ],
        check=True,
        capture_output=True,
    )
    url = "http://" + subprocess.check_output(
        ["docker", "port", container_name, "6333/tcp"], text=True
    ).strip()
    deadline = time.monotonic() + 30
    while True:
        try:
            with urlopen(url + "/readyz", timeout=1) as response:
                if response.status == 200:
                    return url
        except OSError:
            pass
        if time.monotonic() > deadline:
            raise RuntimeError("Qdrant descartável indisponível")
        time.sleep(0.2)


def main() -> None:
    port = int(os.environ.get("E2E_API_PORT", "18001"))
    repo_root = Path(__file__).resolve().parents[3]
    env_settings = read_settings()
    has_gemini_key = bool(env_settings.get("GEMINI_API_KEY"))
    use_real_models = has_gemini_key and os.environ.get("E2E_MODEL_MODE") != "doubles"

    run_id = uuid4().hex
    db_name = f"test_web_estudo_{run_id}"
    qdrant_container = f"test-web-estudo-qdrant-{run_id}"

    admin = create_lineage_engine()
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{db_name}" TEMPLATE template0'))

    engine = create_engine(admin.url.set(database=db_name), hide_parameters=True)
    worker_proc: subprocess.Popen[str] | None = None
    worker_tmpdir = tempfile.TemporaryDirectory(prefix="training-e2e-worker-")
    qdrant_started = False
    qdrant_client = None
    pipelines: list[object] = []

    try:
        migrate(engine, "head")
        db_url = engine.url
        engine.dispose()

        qdrant_url = _start_qdrant(qdrant_container)
        qdrant_started = True

        attempt_secret = os.environ.get("API_ATTEMPT_KEY_SECRET") or secrets.token_hex(32)

        worker_env = os.environ.copy()
        worker_env.update(
            APP_POSTGRES_DB=db_name,
            APP_POSTGRES_HOST=db_url.host or "127.0.0.1",
            APP_POSTGRES_PORT=str(db_url.port or 5432),
            APP_POSTGRES_USER=db_url.username or "",
            APP_POSTGRES_PASSWORD=db_url.password or "",
            QDRANT_URL=qdrant_url,
            PROMPT_SOURCE="offline",
            LANGFUSE_TRACING_ENABLED="false",
            CHAT_RERANKER_CALIBRATION=str(
                repo_root / "packages/retrieval/calibration/bge-v1.json"
            ),
            HF_HUB_OFFLINE="1",
            API_ATTEMPT_KEY_SECRET=attempt_secret,
            WORKER_TMPDIR=worker_tmpdir.name,
            LITELLM_LOG="WARNING",
            OPENAI_LOG="WARNING",
        )
        os.environ.update(
            QDRANT_URL=qdrant_url,
            PROMPT_SOURCE="offline",
            LANGFUSE_TRACING_ENABLED="false",
            CHAT_RERANKER_CALIBRATION=worker_env["CHAT_RERANKER_CALIBRATION"],
            HF_HUB_OFFLINE="1",
        )

        # Sobe o worker real da fila de documentos apontando para o banco e Qdrant descartáveis.
        worker_proc = subprocess.Popen(
            ["uv", "run", "--package", "training-worker", "python", "-m", "training_worker.cli"],
            cwd=str(repo_root),
            env=worker_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )

        settings = ApiSettings(
            database_url=db_url,
            attempt_key_secret=attempt_secret,
            cookie_secure=True,
            session_lifetime_seconds=3600,
            password_min_length=12,
            login_max_failures_per_account=10,
            login_max_failures_per_origin=60,
            login_window_seconds=900,
            register_max_per_origin=60,
            register_window_seconds=3600,
            chat_turn_timeout_seconds=180,
        )
        app = create_app(settings)

        if not use_real_models:
            from qdrant_client import QdrantClient
            from training_generation.chat import ChatPipeline
            from training_ingestion.indexing import QdrantIndex

            models = _DeterministicChatModels()
            qdrant_client = QdrantClient(url=qdrant_url, cloud_inference=True)
            index = QdrantIndex(qdrant_client, ModelSettings(qdrant_url=qdrant_url))
            index.ensure_collection()

            def factory(*, progress):
                pipeline = ChatPipeline(
                    app.state.lineage_engine,
                    models,
                    index,
                    models,
                    _DeterministicReranker(),
                    progress=progress,
                )
                pipelines.append(pipeline)
                return pipeline

            app.state.chat_pipeline_factory = factory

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
        for pipeline in pipelines:
            provider = getattr(pipeline, "provider", None)
            if provider is not None:
                provider.shutdown()
        if qdrant_client is not None:
            qdrant_client.close()
        if worker_proc is not None and worker_proc.poll() is None:
            worker_proc.terminate()
            try:
                worker_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker_proc.kill()
        worker_tmpdir.cleanup()
        if qdrant_started:
            subprocess.run(
                ["docker", "rm", "-f", qdrant_container],
                check=False,
                capture_output=True,
            )
        engine.dispose()
        try:
            with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
        finally:
            admin.dispose()


if __name__ == "__main__":
    main()
    sys.exit(0)
