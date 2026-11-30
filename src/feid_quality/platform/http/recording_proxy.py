"""A small reverse proxy on this machine: it forwards what it receives to a target, unchanged, and tells each exchange
to whoever listens BEFORE answering (so what is learnt never lags behind what was let through). Knows no module (R7)."""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import urlsplit

import httpx

MAX_BODY = 5_000_000
TIMEOUT_S = 30
HOP_BY_HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers',
              'transfer-encoding', 'upgrade', 'host', 'content-length', 'content-encoding'}
_log = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class Exchange:
    method: str
    path: str
    query: str
    request_text: str
    status: int
    response_text: str
    duration_ms: float


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, headers=()) -> None:
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _refuse(self, status: int, message: str) -> None:
        self._send(status, json.dumps({'error': f'tap: {message}'}, ensure_ascii=False).encode('utf-8'),
                   [('Content-Type', 'application/json; charset=utf-8')])

    def _body(self) -> bytes | None:
        """What was sent, whole or in chunks; None when it is too large."""
        if 'chunked' not in (self.headers.get('Transfer-Encoding') or '').lower():
            length = int(self.headers.get('Content-Length') or 0)
            return None if length > MAX_BODY else self.rfile.read(length) if length else b''
        body = b''
        while True:
            size = int(self.rfile.readline().split(b';')[0].strip() or b'0', 16)
            if not size:
                while self.rfile.readline().strip():   # trailers
                    pass
                return body
            if len(body) + size > MAX_BODY:
                return None
            body += self.rfile.read(size)
            self.rfile.readline()

    def _forward(self) -> None:
        proxy: RecordingProxy = self.server.proxy
        body = self._body()
        if body is None:
            return self._refuse(413, f'el cuerpo supera {MAX_BODY // 1_000_000} MB')
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
        started = time.perf_counter()
        try:
            answer = proxy.client.request(self.command, proxy.target + self.path, content=body, headers=headers)
        except httpx.HTTPError as exc:
            _log.warning('tap %s: the target did not answer (%s)', proxy.name, exc)
            return self._refuse(502, f'el componente destino no respondió ({type(exc).__name__})')
        duration = (time.perf_counter() - started) * 1000
        parts = urlsplit(self.path)
        proxy.observe(Exchange(method=self.command, path=parts.path, query=parts.query,
                               request_text=body.decode('utf-8', 'replace'), status=answer.status_code,
                               response_text=answer.text, duration_ms=duration))
        self._send(answer.status_code, answer.content,
                   [(k, v) for k, v in answer.headers.multi_items() if k.lower() not in HOP_BY_HOP])

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _forward


class _Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != 'nt'   # on Windows, reusing takes a port another program is listening on


class RecordingProxy:
    """Listens as soon as it is made; `close` when done. OSError when the port is taken."""

    def __init__(self, name: str, port: int, target: str, on_exchange: Callable[[Exchange], None]) -> None:
        self.name, self.port, self.target, self._on_exchange = name, port, target.rstrip('/'), on_exchange
        self.calls = 0
        self._lock = threading.Lock()
        self._server = _Server(('127.0.0.1', port), _Handler)
        self._server.proxy = self
        self.client = httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, trust_env=False)
        threading.Thread(target=self._server.serve_forever, name=f'tap-{port}', daemon=True).start()

    def observe(self, exchange: Exchange) -> None:
        with self._lock:   # one at a time: each observation builds on the one before
            try:
                self._on_exchange(exchange)
                self.calls += 1
            except Exception:   # observing must never break the traffic being observed
                _log.exception('tap %s: an exchange was not recorded', self.name)

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self.client.close()
