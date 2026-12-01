"""T-029: prova HTTP única com API, worker e provedores reais; não coletado.

HTTPS loopback com certificado efêmero confiado só pelo cliente de prova;
cookie Secure de produto preservado. Nenhum retry de submissão.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
from urllib.request import urlopen
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text
from training_contracts import ChatResponse
from training_lineage import create_lineage_engine, migrate
from training_llm import read_settings

BASE = Path('governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-029/real')
MESSAGE = 'Gere 1 flashcard em modo cobertura, cobrindo o documento inteiro fornecido sobre membrana celular.'
CONTENT = '''# Membrana celular

A membrana celular delimita a célula e separa o citoplasma do meio externo. Ela regula a entrada e a saída de substâncias e ajuda a manter condições adequadas para as reações metabólicas. Essa permeabilidade seletiva permite controlar a composição interna sem isolar completamente a célula.

A estrutura básica da membrana é uma bicamada de fosfolipídios. As regiões hidrofílicas dessas moléculas ficam voltadas para os meios aquosos, enquanto as regiões hidrofóbicas ficam no interior da bicamada. Essa organização forma uma barreira que dificulta a passagem livre de íons e moléculas polares.

Proteínas inseridas na membrana participam do transporte de substâncias. Canais permitem a passagem de determinados íons, e proteínas carreadoras transportam moléculas específicas. No transporte passivo, o deslocamento acompanha o gradiente de concentração; no transporte ativo, pode ocorrer contra esse gradiente com gasto de energia.

A membrana também participa da comunicação celular. Receptores reconhecem sinais do ambiente e iniciam respostas dentro da célula. Componentes da superfície ajudam no reconhecimento entre células e na adesão aos tecidos. Transporte seletivo, comunicação e delimitação atuam juntos na manutenção do funcionamento celular.
'''.encode()


def main():
    BASE.mkdir(mode=0o700, parents=True, exist_ok=False)
    run = uuid4().hex
    name, container = 'test_t029_real_' + run, 'test-t029-real-qdrant-' + run
    manifest = dict(inicio=datetime.now(timezone.utc).isoformat(), run_id=run,
        status='Não executado', database=name, container=container, worker_execucoes=0,
        chat_execucoes=0, upload_execucoes=0, repeticao_para_obter_sucesso=False,
        langfuse=False, mensagem=MESSAGE, source_sha256=sha256(CONTENT).hexdigest())
    redactions = [v for k, v in read_settings().items()
                  if v and any(part in k for part in ('PASSWORD', 'API_KEY', 'SECRET'))]
    def save(filename, value):
        if not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False, indent=2, default=str)
        for secret in redactions:
            value = value.replace(secret, '[REMOVIDO]')
        fd = os.open(BASE / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as stream:
            stream.write(value)
    save('source.md', CONTENT.decode())
    admin = db = server = None
    created = started = False
    server_log = tempfile.TemporaryFile(mode='w+')
    tls = tempfile.TemporaryDirectory(prefix='t029-tls-')
    cleanup = {}
    try:
        # Credenciais só da configuração local existente, nunca persistidas.
        assert read_settings().get('GEMINI_API_KEY'), 'Credencial ausente'
        admin = create_lineage_engine()
        with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
            connection.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
        created = True
        db = create_engine(admin.url.set(database=name), hide_parameters=True)
        migrate(db, 'head')
        subprocess.run(['docker', 'run', '--pull=never', '--rm', '-d', '--name', container,
            '-p', '127.0.0.1::6333', '-e', 'QDRANT__TELEMETRY_DISABLED=true',
            'qdrant/qdrant:v1.20.2'], check=True, capture_output=True)
        started = True
        qurl = 'http://' + subprocess.check_output(['docker', 'port', container, '6333/tcp'], text=True).strip()
        deadline = time.monotonic() + 30
        while True:
            try:
                with urlopen(qurl + '/readyz', timeout=1) as response:
                    assert response.status == 200
                break
            except (OSError, AssertionError):
                if time.monotonic() > deadline:
                    raise RuntimeError('Qdrant indisponível') from None
                time.sleep(.2)
        env = os.environ.copy()
        url = db.url
        key = secrets.token_hex(32)
        redactions.append(key)
        env.update(APP_POSTGRES_DB=name, APP_POSTGRES_HOST=url.host,
            APP_POSTGRES_PORT=str(url.port or 5432), APP_POSTGRES_USER=url.username,
            APP_POSTGRES_PASSWORD=url.password, QDRANT_URL=qurl, PROMPT_SOURCE='offline',
            LANGFUSE_TRACING_ENABLED='false', API_ATTEMPT_KEY_SECRET=key,
            CHAT_RERANKER_CALIBRATION='packages/retrieval/calibration/bge-v1.json',
            LITELLM_LOG='WARNING', OPENAI_LOG='WARNING', HF_HUB_OFFLINE='1',
            API_CHAT_TURN_TIMEOUT_SECONDS='300')
        with socket.socket() as socket_probe:
            socket_probe.bind(('127.0.0.1', 0))
            port = socket_probe.getsockname()[1]
        cert, private_key = Path(tls.name)/'certificate.pem', Path(tls.name)/'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
            '-keyout', str(private_key), '-out', str(cert), '-days', '1', '-subj', '/CN=127.0.0.1',
            '-addext', 'subjectAltName=IP:127.0.0.1'], check=True, capture_output=True)
        os.chmod(private_key, 0o600)
        address = f'https://127.0.0.1:{port}'
        manifest['transporte'] = 'HTTPS loopback; certificado efêmero; verificação TLS ativa; cookie Secure real'
        server = subprocess.Popen(['uv', 'run', 'uvicorn', 'training_api.app:app_from_env',
            '--factory', '--host', '127.0.0.1', '--port', str(port), '--log-level', 'warning',
            '--no-access-log', '--ssl-keyfile', str(private_key), '--ssl-certfile', str(cert)], env=env, stdout=server_log, stderr=server_log)
        deadline = time.monotonic() + 90
        with httpx.Client(base_url=address, timeout=360, trust_env=False,
                          verify=ssl.create_default_context(cafile=str(cert))) as client:
            while True:
                if server.poll() is not None:
                    raise RuntimeError('Servidor interrompido')
                try:
                    ready = client.get('/openapi.json')
                    if ready.status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                if time.monotonic() > deadline:
                    raise RuntimeError('API indisponível')
                time.sleep(.2)
            password = secrets.token_urlsafe(24)
            redactions.append(password)
            email = run + '@example.com'
            registration = client.post('/auth/register', json={'email': email, 'password': password})
            manifest['register_http'] = registration.status_code
            assert registration.status_code == 201
            owner = registration.json()['id']
            manifest['owner_id'] = owner
            login = client.post('/auth/login', data={'username': email, 'password': password})
            manifest['login_http'] = login.status_code
            assert login.status_code == 200
            csrf = login.json()['csrf_token']
            token = login.cookies['__Host-training_session']
            redactions.extend([csrf, token])
            headers = {'X-CSRF-Token': csrf}
            manifest['upload_execucoes'] = 1
            upload = client.post('/documents', headers={**headers, 'X-File-Name': 'membrana.md',
                                 'Content-Type': 'application/octet-stream'}, content=CONTENT)
            manifest['upload_http'] = upload.status_code
            manifest['upload_cache_control'] = upload.headers.get('cache-control')
            save('upload.json', upload.json())
            assert upload.status_code == 202
            request_id = upload.json()['pedido_id']
            manifest['pedido_id'] = request_id
            manifest['worker_execucoes'] = 1
            worker = subprocess.run(['uv', 'run', 'training-worker', '--once'], env=env,
                                    capture_output=True, text=True, timeout=180)
            save('worker.stdout.txt', worker.stdout)
            save('worker.stderr.txt', worker.stderr)
            manifest['worker_exit'] = worker.returncode
            listing = client.get('/documents', headers=headers)
            detail = client.get('/documents/' + request_id, headers=headers)
            manifest.update(list_http=listing.status_code, detail_http=detail.status_code,
                list_cache_control=listing.headers.get('cache-control'),
                detail_cache_control=detail.headers.get('cache-control'))
            save('list.json', listing.json())
            save('detail.json', detail.json())
            assert listing.status_code == detail.status_code == 200
            assert any(d['pedido_id'] == request_id and d['estado'] == 'pronto'
                       for d in listing.json()['documentos'])
            assert detail.json()['estado'] == 'pronto'
            version = detail.json()['document_version_id']
            manifest['document_version_id'] = version
            with db.connect() as connection:
                row = connection.execute(text('SELECT j.status, j.attempts, r.owner_id, r.state, '
                    'EXISTS(SELECT 1 FROM document_request_content c WHERE c.request_id=r.request_id) AS bytes '
                    'FROM document_request r JOIN procrastinate_jobs j ON j.id=r.job_id '
                    'WHERE r.request_id=:id'), {'id': request_id}).mappings().one()
            manifest['job_pedido'] = dict(row)
            assert worker.returncode == 0 and row['status'] == 'succeeded' and row['attempts'] == 1
            assert row['owner_id'] == owner and not row['bytes']
            manifest['chat_execucoes'] = 1
            with client.stream('POST', '/chat', headers=headers,
                    json={'session_id': run, 'mensagem': MESSAGE}) as response:
                manifest['chat_http'] = response.status_code
                raw = response.read().decode()
            save('response.sse', raw)
            assert manifest['chat_http'] == 200
            finals = []
            for block in raw.replace('\r\n', '\n').split('\n\n'):
                names = [line[6:].strip() for line in block.splitlines() if line.startswith('event:')]
                values = [line[5:].lstrip() for line in block.splitlines() if line.startswith('data:')]
                if names == ['final']:
                    finals.append(json.loads('\n'.join(values)))
            assert len(finals) == 1
            result = ChatResponse.model_validate(finals[0])
            manifest.update(chat_status=result.status.value, itens=len(result.itens), fontes=len(result.fontes),
                            chat_turn_id=result.chat_turn_id, trace_id=result.trace_id)
            with db.connect() as connection:
                turns = connection.execute(text('SELECT record, response FROM chat_turn WHERE owner_id=:owner'),
                                           {'owner': owner}).mappings().all()
                plans = connection.execute(text('SELECT p.record FROM chat_plan p JOIN chat_turn t USING(chat_turn_id) WHERE t.owner_id=:owner'),
                                           {'owner': owner}).scalars().all()
                citations = connection.execute(text('SELECT record FROM chat_citation WHERE owner_id=:owner'),
                                               {'owner': owner}).scalars().all()
            save('chat-registros.json', {'turnos': [dict(t) for t in turns], 'planos': plans, 'citacoes': citations})
            assert len(turns) == 1 and turns[0]['response'] == result.model_dump(mode='json')
            assert result.status.value == 'ok' and result.itens and result.fontes
            assert all(source.document_version_id == version for source in result.fontes)
            assert plans and turns[0]['record']['modo'] == 'cobertura'
            manifest['modo_confirmado'] = turns[0]['record']['modo']
            manifest['status'] = 'Passou'
    except Exception as exc:
        manifest.update(status='Bloqueado' if not manifest['upload_execucoes'] else 'Falhou',
                        tipo_erro=type(exc).__name__)
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=30)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=10)
            cleanup['http_parado'] = server.poll() is not None
        server_log.seek(0)
        save('api.log', server_log.read())
        server_log.close()
        tls.cleanup()
        cleanup['tls_removido'] = not Path(tls.name).exists()
        if db is not None:
            db.dispose()
        if created:
            try:
                with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
                    connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
                cleanup['database_removido'] = True
            except Exception:
                cleanup['database_removido'] = False
        if admin is not None:
            admin.dispose()
        if started:
            removed = subprocess.run(['docker', 'rm', '-f', container], capture_output=True)
            cleanup['container_removido'] = removed.returncode == 0
        manifest.update(limpeza=cleanup, fim=datetime.now(timezone.utc).isoformat())
        manifest['snapshot_sha256'] = {str(p): sha256(p.read_bytes()).hexdigest()
            for p in [*Path('apps/api/src/training_api').glob('*.py'), Path(__file__)]}
        save('manifest.json', manifest)
        print(json.dumps({'status': manifest['status'], 'manifest': str(BASE/'manifest.json'), 'limpeza': cleanup}))
    return 0 if manifest['status'] == 'Passou' else 1


if __name__ == '__main__':
    raise SystemExit(main())
