"""Verificações de DEP-PRX-001 — borda Caddy com TLS, redirecionamento HTTP->HTTPS, cabeçalhos e SSE sem buffer."""

from __future__ import annotations

from pathlib import Path
import re
import time

import httpx
import pytest
import yaml

from conftest import (
    CADDYFILE,
    REPO_ROOT,
    disposable_compose_project,
    find_free_port,
    require_compose_prod,
    run_compose,
    sample_prod_env,
    write_env_file,
)

# Dublê de upstream exclusivamente para testar o roteamento e o SSE sem buffer do Caddy real.
_API_SSE_PROBE_SERVER = r"""
import http.server
import socketserver
import time

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path in ("/openapi.json", "/probe"):
            body = b'{"openapi":"3.1.0","probe":"api"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/sse-probe":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            for idx in (1, 2, 3):
                chunk = f"data: evento-{idx}\n\n".encode("utf-8")
                self.wfile.write(chunk)
                self.wfile.flush()
                if idx < 3:
                    time.sleep(0.8)
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

Server(("0.0.0.0", 8000), Handler).serve_forever()
"""

_WEB_PROBE_SERVER = r"""
import http.server
import socketserver

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        body = b"web-probe-ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

Server(("0.0.0.0", 3000), Handler).serve_forever()
"""


def test_caddyfile_existe_e_configura_sse_sem_buffer_timeouts_e_hsts() -> None:
    """DEP-PRX-001: Caddyfile define flush_interval -1, handle_path /api/*, HSTS, max_size 21MB e timeouts >= 300s."""
    assert CADDYFILE.is_file(), f"Arquivo ausente: {CADDYFILE.relative_to(REPO_ROOT)}"
    text = CADDYFILE.read_text(encoding="utf-8")

    assert "flush_interval -1" in text, "Caddyfile deve usar flush_interval -1 para SSE sem buffer"
    assert "handle_path /api/*" in text, "Caddyfile deve encaminhar /api/* removendo o prefixo com handle_path"
    assert "Strict-Transport-Security" in text and "max-age=31536000" in text, (
        "Caddyfile deve enviar Strict-Transport-Security com max-age=31536000"
    )
    assert "includeSubDomains" not in text and "preload" not in text, (
        "HSTS não deve incluir includeSubDomains/preload antes da decisão de domínio (design.md)"
    )
    assert re.search(r"max_size\s+21\s*(MB|MiB)", text), "Caddyfile deve limitar /api/* a 21MB"
    assert re.search(r"read_timeout\s+3\d\ds", text), "read_timeout da API deve ser >= 300s"
    assert re.search(r"write_timeout\s+3\d\ds", text), "write_timeout da API deve ser >= 300s"
    assert re.search(r"write\s+0\b", text), "Timeout global de escrita dos servidores deve ser 0 para SSE"


@pytest.mark.stack
def test_caddy_redireciona_http_aplica_cabecalhos_e_entrega_sse_incremental(
    tmp_path: Path,
) -> None:
    """DEP-PRX-001: prova viva com Caddy real (redirecionamento HTTP->HTTPS, HSTS, roteamento e SSE incremental)."""
    require_compose_prod()
    assert CADDYFILE.is_file(), f"Arquivo ausente: {CADDYFILE.relative_to(REPO_ROOT)}"

    http_port = find_free_port()
    https_port = find_free_port()
    env = sample_prod_env(SITE_ADDRESS="localhost", CADDY_TLS="internal")
    env_file = write_env_file(tmp_path, env)

    override_path = tmp_path / "override-caddy-probe.yaml"
    override_doc = {
        "services": {
            "caddy": {
                "ports": [
                    f"127.0.0.1:{http_port}:80",
                    f"127.0.0.1:{https_port}:443",
                ],
            },
            "api": {
                "image": "python:3.13-slim",
                "command": ["python", "-u", "-c", _API_SSE_PROBE_SERVER],
                "depends_on": {},
                "networks": ["edge"],
                "healthcheck": {
                    "test": [
                        "CMD",
                        "python",
                        "-c",
                        "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:8000/openapi.json').status == 200",
                    ],
                    "interval": "2s",
                    "timeout": "3s",
                    "retries": 15,
                    "start_period": "1s",
                },
            },
            "web": {
                "image": "python:3.13-slim",
                "command": ["python", "-u", "-c", _WEB_PROBE_SERVER],
                "depends_on": {},
                "networks": ["edge"],
                "healthcheck": {
                    "test": [
                        "CMD",
                        "python",
                        "-c",
                        "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:3000/').status == 200",
                    ],
                    "interval": "2s",
                    "timeout": "3s",
                    "retries": 15,
                    "start_period": "1s",
                },
            },
        }
    }
    # Usa !override para substituir listas/mapas do compose base sem conflito de portas 80/443 no host
    raw_override = yaml.safe_dump(override_doc, sort_keys=False)
    raw_override = raw_override.replace("ports:\n", "ports: !override\n")
    raw_override = raw_override.replace("depends_on: {}\n", "depends_on: !override {}\n")
    raw_override = raw_override.replace("networks:\n    - edge\n", "networks: !override\n    - edge\n")
    override_path.write_text(raw_override, encoding="utf-8")

    with disposable_compose_project("dep-prx", env_file, extra_files=(override_path,)) as project:
        up = run_compose(
            env_file,
            ["up", "-d", "--wait", "caddy"],
            project=project,
            extra_files=(override_path,),
            check=False,
            timeout=180,
        )
        assert up.returncode == 0, f"Subida do Caddy falhou:\nSTDOUT:\n{up.stdout}\nSTDERR:\n{up.stderr}"

        # Extrai a CA interna gerada pelo Caddy para validar TLS de verdade
        ca_cert = tmp_path / "caddy-root.crt"
        for _ in range(15):
            ca_proc = run_compose(
                env_file,
                ["exec", "-T", "caddy", "cat", "/data/caddy/pki/authorities/local/root.crt"],
                project=project,
                extra_files=(override_path,),
                check=False,
                timeout=15,
            )
            if ca_proc.returncode == 0 and "BEGIN CERTIFICATE" in ca_proc.stdout:
                ca_cert.write_text(ca_proc.stdout, encoding="utf-8")
                break
            time.sleep(0.5)
        assert ca_cert.is_file(), "Não foi possível obter a CA interna do Caddy"

        # 1. HTTP redireciona para HTTPS (DEP-PRX-001, cenário 2)
        with httpx.Client(follow_redirects=False, timeout=10.0) as plain:
            resp_http = plain.get(f"http://127.0.0.1:{http_port}/", headers={"Host": "localhost"})
            assert resp_http.status_code in (301, 308), f"Esperado redirecionamento HTTP->HTTPS, obtido {resp_http.status_code}"
            location = resp_http.headers.get("location", "")
            assert location.startswith("https://localhost"), f"Location inesperado: {location!r}"

        # 2. HTTPS com CA interna do Caddy: cabeçalhos de segurança e roteamento web vs /api/*
        with httpx.Client(verify=str(ca_cert), timeout=30.0) as tls_client:
            resp_web = tls_client.get(f"https://localhost:{https_port}/")
            assert resp_web.status_code == 200
            assert "web-probe-ok" in resp_web.text
            hsts = resp_web.headers.get("strict-transport-security", "")
            assert "max-age=31536000" in hsts, f"Cabeçalho HSTS ausente/inválido: {hsts!r}"
            assert resp_web.headers.get("x-content-type-options", "").lower() == "nosniff"

            resp_oa = tls_client.get(f"https://localhost:{https_port}/api/openapi.json")
            assert resp_oa.status_code == 404, (
                f"/api/openapi.json deve ser bloqueado com 404 na borda (B1), obtido {resp_oa.status_code}"
            )

            resp_api = tls_client.get(f"https://localhost:{https_port}/api/probe")
            assert resp_api.status_code == 200
            assert resp_api.json().get("probe") == "api", "Prefixo /api não foi removido antes de encaminhar à api"

            # 3. SSE incremental pelo Caddy: mede o intervalo real entre a chegada de cada evento
            arrivals: list[tuple[str, float]] = []
            with tls_client.stream("GET", f"https://localhost:{https_port}/api/sse-probe") as stream:
                assert stream.status_code == 200
                assert "text/event-stream" in stream.headers.get("content-type", "")
                assert "content-encoding" not in {k.lower() for k in stream.headers.keys()}, (
                    "Resposta SSE em /api/* não deve ser comprimida"
                )
                for line in stream.iter_lines():
                    if line.startswith("data: "):
                        arrivals.append((line, time.monotonic()))
            t_end = time.monotonic()

            assert [ev for ev, _ in arrivals] == ["data: evento-1", "data: evento-2", "data: evento-3"]
            delta_1_2 = arrivals[1][1] - arrivals[0][1]
            delta_2_3 = arrivals[2][1] - arrivals[1][1]
            assert delta_1_2 >= 0.4, f"Eventos 1->2 chegaram juntos (buffer no proxy): delta={delta_1_2:.3f}s"
            assert delta_2_3 >= 0.4, f"Eventos 2->3 chegaram juntos (buffer no proxy): delta={delta_2_3:.3f}s"
            assert (t_end - arrivals[0][1]) >= 1.0, (
                f"Primeiro evento não chegou antes do fim do stream: {t_end - arrivals[0][1]:.3f}s"
            )
