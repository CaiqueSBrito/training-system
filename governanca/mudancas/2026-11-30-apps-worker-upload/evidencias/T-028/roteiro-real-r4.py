"""Prova T-028 de execução única, sem dublês nem chamadas repetidas para passar.

Não é coletado por pytest. Usa somente .env já existente para credenciais, cria
um banco e um container Qdrant exclusivos, e remove somente esses recursos.
"""
from datetime import datetime, timezone
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import secrets as secretlib
import socket
import ssl
import tempfile
import httpx
import time
from urllib.request import urlopen
from uuid import uuid4

from qdrant_client import QdrantClient
from sqlalchemy import create_engine, text
from training_lineage import create_lineage_engine, migrate
from training_llm import read_settings

BASE = Path('governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/real-r4')
MESSAGE = 'Gere 1 flashcard em modo cobertura, cobrindo o documento inteiro fornecido sobre membrana celular.'
CONTENT = ('# Membrana celular\n\n'
    'A membrana celular delimita a célula e separa o citoplasma do meio externo. '
    'Ela regula a entrada e a saída de substâncias e ajuda a manter condições '
    'adequadas para as reações metabólicas. Essa permeabilidade seletiva permite '
    'controlar a composição interna sem isolar completamente a célula.\n\n'
    'A estrutura básica da membrana é uma bicamada de fosfolipídios. As regiões '
    'hidrofílicas dessas moléculas ficam voltadas para os meios aquosos, enquanto '
    'as regiões hidrofóbicas ficam no interior da bicamada. Essa organização '
    'forma uma barreira que dificulta a passagem livre de íons e moléculas polares.\n\n'
    'Proteínas inseridas na membrana participam do transporte de substâncias. '
    'Canais permitem a passagem de determinados íons, e proteínas carreadoras '
    'transportam moléculas específicas. No transporte passivo, o deslocamento '
    'acompanha o gradiente de concentração; no transporte ativo, pode ocorrer '
    'contra esse gradiente com gasto de energia.\n\n'
    'A membrana também participa da comunicação celular. Receptores reconhecem '
    'sinais do ambiente e iniciam respostas dentro da célula. Componentes da '
    'superfície ajudam no reconhecimento entre células e na adesão aos tecidos. '
    'Transporte seletivo, comunicação e delimitação atuam juntos na manutenção '
    'do funcionamento celular.\n').encode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, default=BASE)
    output = parser.parse_args()
    global_base = output.output_dir
    # Nunca sobrescreve uma prova anterior; qualquer nova execução exige autorização.
    base = global_base
    base.mkdir(mode=0o700, parents=True, exist_ok=False)
    run = uuid4().hex
    name, container = 'test_t028_r4_' + run, 'test-t028-r4-qdrant-' + run
    owner = None
    manifest = dict(inicio=datetime.now(timezone.utc).isoformat(), run_id=run,
                    status='Não executado', owner=owner, database=name, container=container,
                    sha256=sha256(CONTENT).hexdigest(), worker_execucoes=0, chat_execucoes=0,
                    langfuse=False, repeticao_para_obter_sucesso=False)
    engine = admin = client = None
    db_created = container_created = False
    server = api = None
    server_log = tempfile.TemporaryFile(mode='w+')
    runtime_dir = tempfile.TemporaryDirectory(prefix='t028-r4-private-')
    secrets = [v for k, v in read_settings().items()
               if v and any(part in k for part in ('PASSWORD', 'API_KEY', 'SECRET'))]
    def save(name, value):
        if isinstance(value, str):
            for secret in secrets:
                value = value.replace(secret, '[REMOVIDO]')
        else:
            value = json.dumps(value, ensure_ascii=False, indent=2)
            for secret in secrets:
                value = value.replace(secret, '[REMOVIDO]')
        path = base / name
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w') as stream:
            stream.write(value)
    try:
        assert read_settings().get('GEMINI_API_KEY'), 'gemini_ausente'
        assert read_settings().get('OPENROUTER_API_KEY'), 'openrouter_ausente'
        save('source.md', CONTENT.decode())
        manifest['script_sha256'] = sha256(Path(__file__).read_bytes()).hexdigest()
        manifest['git_head'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
        admin = create_lineage_engine()
        with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
        db_created = True
        engine = create_engine(admin.url.set(database=name), hide_parameters=True)
        migrate(engine, 'head')
        subprocess.run(['docker', 'run', '--pull=never', '--rm', '-d', '--name', container,
                        '-p', '127.0.0.1::6333', '-e', 'QDRANT__TELEMETRY_DISABLED=true',
                        'qdrant/qdrant:v1.20.2'], check=True, capture_output=True)
        container_created = True
        qurl = 'http://' + subprocess.check_output(['docker', 'port', container, '6333/tcp'], text=True).strip()
        deadline = time.monotonic()+30
        while True:
            try:
                with urlopen(qurl+'/readyz', timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                if time.monotonic() > deadline:
                    raise RuntimeError('qdrant_indisponivel') from None
                time.sleep(.2)
        env = os.environ.copy()
        url = engine.url
        env.update(APP_POSTGRES_DB=name, APP_POSTGRES_HOST=url.host,
                   APP_POSTGRES_PORT=str(url.port or 5432), APP_POSTGRES_USER=url.username,
                   APP_POSTGRES_PASSWORD=url.password, QDRANT_URL=qurl,
                   PROMPT_SOURCE='offline', LANGFUSE_TRACING_ENABLED='false',
                   LITELLM_LOG='WARNING', OPENAI_LOG='WARNING', HF_HUB_OFFLINE='1')
        manifest['prompt_source'] = 'offline (ADR-0016; explícito só no subprocesso)'
        manifest['mensagem_chat'] = MESSAGE
        # API HTTP real em loopback HTTPS; não altera autenticação nem CSRF.
        from training_worker.config import WorkerSettings
        settings = WorkerSettings(database_url=engine.url)
        limits = {key: getattr(settings, key) for key in ('memory_bytes', 'address_space_bytes',
            'cpu_seconds', 'file_bytes', 'wall_seconds', 'document_timeout', 'max_num_pages', 'max_file_size')}
        env.update({'WORKER_'+key.upper(): str(value) for key, value in limits.items()})
        env['WORKER_TMPDIR'] = str(Path(runtime_dir.name)/'worker')
        env['WORKER_CONCURRENCY'] = '1'
        manifest.update(limites_padrao=limits, worker_spawn=True, upload_execucoes=0)
        for key in ('API_ATTEMPT_KEY_SECRET', 'API_CSRF_SECRET'):
            value = secretlib.token_hex(32)
            secrets.append(value)
            env[key] = value
        env['CHAT_RERANKER_CALIBRATION'] = 'packages/retrieval/calibration/bge-v1.json'
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        cert, private = Path(runtime_dir.name)/'cert.pem', Path(runtime_dir.name)/'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
            '-keyout', str(private), '-out', str(cert), '-days', '1', '-subj', '/CN=127.0.0.1',
            '-addext', 'subjectAltName=IP:127.0.0.1'], check=True, capture_output=True)
        os.chmod(private, 0o600)
        address = f'https://127.0.0.1:{port}'
        manifest['transporte_api'] = 'HTTPS loopback; certificado efêmero verificado; cookie Secure e CSRF reais'
        server = subprocess.Popen(['uv', 'run', 'uvicorn', 'training_api.app:app_from_env',
            '--factory', '--host', '127.0.0.1', '--port', str(port), '--log-level', 'warning',
            '--no-access-log', '--ssl-keyfile', str(private), '--ssl-certfile', str(cert)],
            env=env, stdout=server_log, stderr=server_log)
        api = httpx.Client(base_url=address, timeout=90, trust_env=False,
            verify=ssl.create_default_context(cafile=str(cert)))
        deadline = time.monotonic()+90
        while True:
            if server.poll() is not None:
                raise RuntimeError('api_interrompida')
            try:
                if api.get('/openapi.json').status_code == 200:
                    break
            except httpx.ConnectError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError('api_indisponivel')
            time.sleep(.2)
        password = secretlib.token_urlsafe(24)
        secrets.append(password)
        email = run+'@example.com'
        registration = api.post('/auth/register', json={'email': email, 'password': password})
        manifest['register_http'] = registration.status_code
        assert registration.status_code == 201
        owner = registration.json()['id']
        manifest['owner'] = owner
        login = api.post('/auth/login', data={'username': email, 'password': password})
        manifest['login_http'] = login.status_code
        assert login.status_code == 200
        csrf = login.json()['csrf_token']
        secrets.extend([csrf, login.cookies['__Host-training_session']])
        manifest['upload_execucoes'] = 1
        upload = api.post('/documents', content=CONTENT, headers={'X-CSRF-Token': csrf,
            'X-File-Name': 'membrana.md', 'Content-Type': 'application/octet-stream'})
        manifest['upload_http'] = upload.status_code
        save('upload.json', upload.json())
        assert upload.status_code == 202
        request_id = upload.json()['pedido_id']
        with engine.connect() as conn:
            job = conn.scalar(text('SELECT job_id FROM document_request WHERE request_id=:id'), {'id': request_id})
        manifest.update(request_id=request_id, job_id=job, worker_execucoes=1)
        worker = subprocess.run(['uv', 'run', 'training-worker', '--once'], env=env,
                                 capture_output=True, text=True, timeout=660)
        save('worker.stdout.txt', worker.stdout)
        save('worker.stderr.txt', worker.stderr)
        manifest['worker_exit'] = worker.returncode
        with engine.connect() as conn:
            row = conn.execute(text('SELECT state, reason, document_version_id, requeues FROM document_request WHERE request_id=:id'), {'id': request_id}).mappings().one()
            job_row = conn.execute(text('SELECT status,attempts FROM procrastinate_jobs WHERE id=:id'), {'id': job}).mappings().one()
            has_bytes = conn.scalar(text('SELECT EXISTS(SELECT 1 FROM document_request_content WHERE request_id=:id)'), {'id': request_id})
        manifest.update(pedido=dict(row), job=dict(job_row), bytes_presentes=has_bytes)
        if worker.returncode != 0 or row['state'] != 'pronto' or job_row['status'] != 'succeeded' or job_row['attempts'] != 1 or has_bytes:
            manifest['status'] = 'Falhou'
            manifest['motivo'] = 'worker_nao_concluiu_primeira_execucao'
            return 1
        detail = api.get('/documents/'+request_id)
        save('detail.json', detail.json())
        assert detail.status_code == 200 and detail.json()['estado'] == 'pronto'
        version = row['document_version_id']
        with engine.connect() as conn:
            scope = conn.execute(text("""SELECT v.document_version_id FROM document_version v
                JOIN ingestion_reservation r USING(document_version_id)
                WHERE v.owner_id=:owner AND r.owner_id=:owner AND r.phase='ready'"""), {'owner': owner}).scalars().all()
            chunks = conn.scalar(text('SELECT count(*) FROM chunk WHERE document_version_id=:v'), {'v': version})
        manifest.update(escopo_mesmo_dono=scope, chunks=chunks)
        client = QdrantClient(url=qurl)
        points = client.count('gemini-embedding-2@3072@fmt-v1').count
        manifest['pontos'] = points
        if version not in scope or not chunks or points != chunks:
            raise RuntimeError('escopo_ou_indice_incompleto')
        manifest['chat_execucoes'] = 1
        chat = subprocess.run(['uv', 'run', 'training-chat', '--owner', owner, '--session', run,
            '--version', version, '--message', MESSAGE,
            '--count', '1', '--calibration', 'packages/retrieval/calibration/bge-v1.json',
            '--diagnostics', str(base/'chat-diagnostico.json'), '--request-interval', '6',
            '--max-model-calls', '12'], env=env, capture_output=True, text=True, timeout=300)
        save('chat.stdout.txt', chat.stdout)
        save('chat.stderr.txt', chat.stderr)
        manifest['chat_exit'] = chat.returncode
        try:
            response = json.loads(chat.stdout)
            manifest['chat_status'] = response.get('status')
        except (ValueError, TypeError):
            response = {}
        with engine.connect() as conn:
            citations = conn.execute(text('SELECT record FROM chat_citation WHERE owner_id=:owner'), {'owner': owner}).scalars().all()
            turn_count = conn.scalar(text('SELECT count(*) FROM chat_turn WHERE owner_id=:owner'), {'owner': owner})
            records = conn.execute(text('''SELECT t.record AS turno, t.response AS resposta, p.record AS plano,
                r.record AS recuperacao FROM chat_turn t
                LEFT JOIN chat_plan p ON p.chat_turn_id=t.chat_turn_id
                LEFT JOIN chat_retrieval r ON r.chat_turn_id=t.chat_turn_id
                WHERE t.owner_id=:owner'''), {'owner': owner}).mappings().all()
            authorization = conn.execute(text('''SELECT c.chunk_id, d.revision, d.allowed,
                a.decision_revision AS ack_revision, a.decision_event_id AS ack_event,
                r.phase FROM chunk c JOIN document_version v USING(document_version_id)
                JOIN ingestion_reservation r USING(document_version_id)
                LEFT JOIN effective_chunk_decision d ON d.chunk_id=c.chunk_id AND d.owner_id=v.owner_id
                LEFT JOIN index_ack a ON a.chunk_id=c.chunk_id AND a.owner_id=v.owner_id
                WHERE v.owner_id=:owner AND r.owner_id=:owner'''), {'owner': owner}).mappings().all()
        # Preservar plano, modo, candidatos/score e autorização antes da limpeza:
        # o diagnóstico de uma futura prova não dependerá apenas de tempos/logs.
        save('chat-registros.json', [dict(row) for row in records])
        save('autorizacao.json', [dict(row) for row in authorization])
        save('citacoes.json', citations)
        plans = [dict(row)['plano'] for row in records if dict(row)['plano']]
        save('consultas.json', [plan.get('consultas', []) for plan in plans])
        manifest['autorizacoes_validas'] = bool(authorization) and all(r['allowed'] and r['revision'] == r['ack_revision'] and r['phase'] == 'ready' for r in authorization)
        manifest.update(citacoes=len(citations), turnos=turn_count)
        # O chat efetivamente consultou e persistiu fontes da versão ingerida.
        sources = response.get('fontes', [])
        manifest['fontes_da_versao'] = bool(sources) and all(s.get('document_version_id') == version for s in sources)
        diagnostics = json.loads((base/'chat-diagnostico.json').read_text()) if (base/'chat-diagnostico.json').exists() else {}
        credit = any(error.get('status_code') == 402 for error in diagnostics.get('errors', []))
        # Status/códigos reais, sem sondar fornecedor nem repetir requisição.
        if not credit and '402' in chat.stderr and ('credit' in chat.stderr.lower() or 'payment' in chat.stderr.lower()):
            credit = True
        manifest['openrouter_402'] = credit
        if credit:
            manifest.update(status='Bloqueado', motivo='OpenRouter HTTP 402: crédito insuficiente; sem retry')
        else:
            manifest['status'] = 'Passou' if (chat.returncode == 0 and response.get('status') == 'ok' and citations and turn_count == 1 and manifest['fontes_da_versao'] and manifest['autorizacoes_validas']) else 'Falhou'
        return 0 if manifest['status'] == 'Passou' else 1
    except Exception as exc:
        manifest.update(status='Bloqueado' if manifest['worker_execucoes'] == 0 else 'Falhou',
                        tipo_erro=type(exc).__name__)
        return 1
    finally:
        cleanup = {}
        if api is not None:
            api.close()
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=30)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=10)
            cleanup['api_parada'] = server.poll() is not None
        server_log.seek(0)
        save('api.log', server_log.read())
        server_log.close()
        runtime_dir.cleanup()
        cleanup['tls_tmpdir_removidos'] = not Path(runtime_dir.name).exists()
        if client is not None:
            client.close()
        if engine is not None:
            engine.dispose()
        if db_created:
            try:
                with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
                    conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
                cleanup['database_removido'] = True
            except Exception:
                cleanup['database_removido'] = False
        if admin is not None:
            admin.dispose()
        if container_created:
            result = subprocess.run(['docker', 'rm', '-f', container], capture_output=True)
            cleanup['container_removido'] = result.returncode == 0
        manifest.update(limpeza=cleanup, fim=datetime.now(timezone.utc).isoformat())
        save('manifest.json', manifest)
        print(json.dumps({'status': manifest['status'], 'manifesto': str(base/'manifest.json'), 'limpeza': cleanup}))


if __name__ == '__main__':
    raise SystemExit(main())
