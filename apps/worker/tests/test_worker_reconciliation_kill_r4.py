"""S2: mata um worker real enquanto a reconciliação espera pelo Postgres."""
import os
import subprocess
import sys
import time

from sqlalchemy import text
from training_lineage.fila import TAREFA_RECONCILIACAO


def test_R4_real_worker_killed_during_reconciliation_restarts(database):
    url = database.url
    env = os.environ.copy()
    env.update(APP_POSTGRES_HOST=url.host, APP_POSTGRES_PORT=str(url.port or 5432),
        APP_POSTGRES_DB=url.database, APP_POSTGRES_USER=url.username,
        APP_POSTGRES_PASSWORD=url.password, GEMINI_API_KEY='', OPENROUTER_API_KEY='')
    with database.begin() as conn:
        job = conn.scalar(text("""INSERT INTO procrastinate_jobs(task_name,queue_name,args,queueing_lock)
            VALUES (:task,'documentos',json_build_object('timestamp',0),:queue_lock) RETURNING id"""),
            {'task': TAREFA_RECONCILIACAO, 'queue_lock': TAREFA_RECONCILIACAO})
    process = None
    try:
        with database.begin() as blocker:
            blocker.execute(text('LOCK TABLE document_request IN ACCESS EXCLUSIVE MODE'))
            process = subprocess.Popen([sys.executable, '-m', 'training_worker.cli'], env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic()+15
            while True:
                with database.connect() as conn:
                    blocked = conn.scalar(text("""SELECT count(*) FROM pg_stat_activity
                        WHERE datname=current_database() AND wait_event_type='Lock'
                          AND query LIKE '%FROM document_request r%'"""))
                    doing = conn.scalar(text('SELECT status FROM procrastinate_jobs WHERE id=:id'), {'id': job})
                if blocked and doing == 'doing':
                    break
                assert process.poll() is None, 'worker encerrou antes da reconciliação'
                assert time.monotonic() < deadline, 'reconciliação não atingiu o bloqueio'
                time.sleep(.05)
            process.kill()
            process.wait(timeout=5)
        with database.begin() as conn:
            # Avança só o heartbeat do worker morto, sem aguardar 120 segundos.
            conn.execute(text("UPDATE procrastinate_workers SET last_heartbeat=now()-interval '5 minutes' WHERE id=(SELECT worker_id FROM procrastinate_jobs WHERE id=:id)"), {'id': job})
        restarted = subprocess.run([sys.executable, '-m', 'training_worker.cli', '--once'],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        assert restarted.returncode == 0
        with database.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM procrastinate_jobs WHERE task_name=:task AND status='succeeded'"), {'task': TAREFA_RECONCILIACAO}) >= 1
            assert conn.scalar(text("SELECT count(*) FROM procrastinate_jobs WHERE task_name=:task AND status='doing'"), {'task': TAREFA_RECONCILIACAO}) == 0
    finally:
        if process is not None and process.poll() is None:
            process.kill();process.wait(timeout=5)
