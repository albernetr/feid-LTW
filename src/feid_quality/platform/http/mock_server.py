"""A small server on this machine that answers each request with what a callback decides (WB-23). Knows no module (R7):
who decides what to answer is whoever starts it. It answers browsers' CORS checks itself, so a frontend on another
port can call it."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import urlsplit

MAX_BODY = 5_000_000
CORS = (('Access-Control-Allow-Origin', '*'), ('Access-Control-Allow-Methods', 'GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS'),
        ('Access-Control-Allow-Headers', '*'), ('Access-Control-Expose-Headers', 'X-Mock-Source'))
_log = logging.getLogger(__name__)

# (method, path, query, headers with lowercase names, body text) -> (status, content type, body text, source, delay in ms)
Responder = Callable[[str, str, str, dict, str], tuple[int, str, str, str]]


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, headers=()) -> None:
        self.send_response(status)
        for name, value in (*headers, *CORS):
            self.send_header(name, value)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _answer(self) -> None:
        server: MockServer = self.server.mock
        if self.command == 'OPTIONS':       # the browser's preflight: it is not a call to the contract
            return self._send(204, b'')
        length = int(self.headers.get('Content-Length') or 0)
        if length > MAX_BODY:
            return self._send(413, b'{"error": "mock: el cuerpo es demasiado grande"}', [('Content-Type', 'application/json')])
        body = self.rfile.read(length).decode('utf-8', 'replace') if length else ''
        parts = urlsplit(self.path)
        try:
            status, content_type, text, source, delay_ms = server.respond(self.command, parts.path, parts.query,
                                                                {k.lower(): v for k, v in self.headers.items()}, body)
        except Exception as exc:   # whoever decides failed: say so, never leave the caller waiting
            _log.exception('mock %s: it could not answer', server.name)
            status, content_type, source, delay_ms = 500, 'application/json', 'none', 0
            text = json.dumps({'error': f'mock: no pudo responder ({type(exc).__name__})'}, ensure_ascii=False)
        server.served(source)
        if delay_ms > 0:
            time.sleep(delay_ms / 1000)
        self._send(status, text.encode('utf-8'), [('Content-Type', f'{content_type}; charset=utf-8'), ('X-Mock-Source', source)])

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _answer


class _Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != 'nt'   # on Windows, reusing takes a port another program is listening on


class MockServer:
    """Listens as soon as it is made; `close` when done. OSError when the port is taken."""

    def __init__(self, name: str, port: int, respond: Responder) -> None:
        self.name, self.port, self.respond = name, port, respond
        self.calls: dict[str, int] = {}     # by what answered: pinned, observed, contract, none
        self._lock = threading.Lock()
        self._server = _Server(('127.0.0.1', port), _Handler)
        self._server.mock = self
        threading.Thread(target=self._server.serve_forever, name=f'mock-{port}', daemon=True).start()

    def served(self, source: str) -> None:
        with self._lock:
            self.calls[source] = self.calls.get(source, 0) + 1

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
