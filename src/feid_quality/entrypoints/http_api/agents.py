"""`/agent/v1/…`: the agents' protocol over HTTP (AGENTS.md, CR-28). Only from this machine and with the token; a web page
cannot call it (there is no CORS and it asks for a header)."""
from __future__ import annotations

import json
import threading
import time
from typing import Callable

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from feid_quality.entrypoints.agents import protocol

MAX_BODY_BYTES = 5 * 1024 * 1024
MAX_FAILED, WINDOW_S = 10, 60        # failed tokens of one address before it has to wait
LOOPBACK, LOCAL_HOSTS = ('127.0.0.1', '::1'), ('127.0.0.1', 'localhost', '[::1]')
NO_TOKEN = 'Falta el token: cabecera Authorization: Bearer <token> (mostrado en el Banco de trabajo → Agente)'


class _Attempts:
    """The failed tokens of each address, in this process's memory."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failed: dict[str, list[float]] = {}

    def exhausted(self, peer: str) -> bool:
        with self._lock:
            now = time.monotonic()
            kept = [t for t in self._failed.get(peer, []) if now - t < WINDOW_S]
            self._failed[peer] = kept
            return len(kept) >= MAX_FAILED

    def add(self, peer: str) -> None:
        with self._lock:
            self._failed.setdefault(peer, []).append(time.monotonic())


def _host(request: Request) -> str:
    host = request.headers.get('host') or ''
    return host[:host.index(']') + 1] if host.startswith('[') and ']' in host else host.split(':')[0]


async def _json(request: Request):
    too_big = HTTPException(413, f'Supera el límite de {MAX_BODY_BYTES // (1024 * 1024)} MB')
    declared = request.headers.get('content-length') or ''
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise too_big
    body = b''
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise too_big
    try:
        return json.loads(body)
    except ValueError as exc:
        raise HTTPException(400, f'El cuerpo no es JSON válido: {exc}') from exc


def register(app: FastAPI, invoke: Callable[..., dict]) -> None:
    """`invoke`: runs a capability as the agent."""
    attempts = _Attempts()

    def guard(request: Request, authorization: str | None) -> None:
        """The address of the socket keeps anybody else out; the Host header, a page of this machine that resolves somebody
        else's domain to it (DNS rebinding)."""
        peer = request.client.host if request.client else ''
        if peer not in LOOPBACK or _host(request) not in LOCAL_HOSTS:
            raise HTTPException(403, 'Solo se acepta acceso local')
        if attempts.exhausted(peer):
            raise HTTPException(429, 'Demasiados intentos con un token incorrecto: espera un minuto')
        token = (authorization or '').removeprefix('Bearer ').strip()
        if not token or len(token) > 500 or not invoke('agents.token.check', {'token': token})['valid']:
            attempts.add(peer)
            raise HTTPException(401, NO_TOKEN)

    async def given(request: Request, authorization: str | None):
        await run_in_threadpool(guard, request, authorization)
        return await _json(request)

    @app.get('/agent/v1/schema')
    def schema():
        return JSONResponse(protocol.schema(invoke))

    @app.post('/agent/v1/validate')
    async def validate(request: Request, authorization: str = Header(None)):
        return JSONResponse(await run_in_threadpool(protocol.validate, invoke, await given(request, authorization)))

    @app.post('/agent/v1/run')
    async def run(request: Request, base_url: str | None = None, authorization: str = Header(None)):
        spec = await given(request, authorization)
        try:
            return JSONResponse(await run_in_threadpool(protocol.run, invoke, spec, base_url=base_url))
        except protocol.Rejected as exc:
            return JSONResponse({'format': protocol.REPORT, 'summary': {'status': 'invalid_spec'}, 'errors': exc.errors}, 422)

    @app.get('/agent/v1/failures/{run_id}')
    def failure(run_id: str, request: Request, format: str = 'json', authorization: str = Header(None)):
        guard(request, authorization)
        try:
            found = protocol.failure(invoke, run_id[:36])
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        return PlainTextResponse(found['brief_markdown']) if format == 'md' else JSONResponse(found)

    @app.get('/agent/v1/specs/schema')
    def bundle_schema():
        return JSONResponse(protocol.bundle_schema(invoke))

    @app.post('/agent/v1/specs/import')
    async def bundle_import(request: Request, project: str | None = None, authorization: str = Header(None)):
        bundle = await given(request, authorization)
        try:
            return JSONResponse(await run_in_threadpool(protocol.import_bundle, invoke, bundle, project))
        except protocol.Rejected as exc:
            return JSONResponse({'format': protocol.BUNDLE, 'valid': False, 'errors': exc.errors}, 422)

    @app.get('/agent/v1/specs/export')
    def bundle_export(project: str, request: Request, authorization: str = Header(None)):
        guard(request, authorization)
        try:
            return JSONResponse(protocol.export_bundle(invoke, project))
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
