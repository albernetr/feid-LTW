"""A client of the Model Context Protocol (JSON-RPC over streamable HTTP): opens a session with a server and calls its
tools. It knows nothing of what the tools do."""
from __future__ import annotations

import itertools
import json

import httpx

PROTOCOL_VERSION = '2024-11-05'
CLIENT = {'name': 'feid-quality', 'version': '2.0'}


class McpError(RuntimeError):
    """The server could not be talked to, or does not speak the protocol."""


class McpToolError(McpError):
    """A tool answered that it could not do what it was asked."""


def text_of(result: dict) -> str:
    """The plain text of what a tool answered."""
    return '\n'.join(p.get('text', '') for p in result.get('content') or [] if p.get('type') == 'text')


def image_of(result: dict) -> str | None:
    """The first image (base64) of what a tool answered, if any."""
    return next((p.get('data') for p in result.get('content') or [] if p.get('type') == 'image'), None)


class McpSession:
    """`with McpSession(url) as session: session.call_tool(...)`: opened and ended with the server."""

    def __init__(self, url: str, *, timeout: float = 10.0) -> None:
        self.url, self.timeout = url, timeout
        self.session_id: str | None = None
        self._protocol: str | None = None
        self._client = httpx.Client(timeout=timeout)
        self._ids = itertools.count(1)

    def __enter__(self) -> McpSession:
        try:
            self.open()
        except McpError:
            self.close()
            raise
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def open(self) -> dict:
        """What the server says of itself."""
        result = self._request('initialize', {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {}, 'clientInfo': CLIENT})
        self._protocol = result.get('protocolVersion')
        self._send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})   # nothing may be called before it
        return result

    def close(self) -> None:
        """Ends the session; a server that is already gone, or has nothing to end, is no problem."""
        if self.session_id:
            try:
                self._client.delete(self.url, headers=self._headers())
            except httpx.HTTPError:
                pass
            self.session_id = None
        self._client.close()

    def call_tool(self, name: str, arguments: dict | None = None) -> dict:
        result = self._request('tools/call', {'name': name, 'arguments': arguments or {}})
        if result.get('isError'):
            raise McpToolError(text_of(result) or f'La herramienta «{name}» devolvió un error.')
        return result

    def _headers(self) -> dict:
        return {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
                **({'Mcp-Session-Id': self.session_id} if self.session_id else {}),
                **({'MCP-Protocol-Version': self._protocol} if self._protocol else {})}

    def _send(self, body: dict) -> httpx.Response:
        try:
            response = self._client.post(self.url, headers=self._headers(), json=body)
        except httpx.TimeoutException as exc:
            raise McpError(f'El servidor MCP no respondió en {int(self.timeout)} s.') from exc
        except httpx.TransportError as exc:
            raise McpError(f'No se pudo conectar al servidor MCP en {self.url} ({type(exc).__name__}).') from exc
        if response.status_code >= 400:
            raise McpError(f'El servidor MCP respondió {response.status_code}: {response.text[:200].strip()}')
        self.session_id = response.headers.get('mcp-session-id') or self.session_id
        return response

    def _request(self, method: str, params: dict) -> dict:
        request_id = next(self._ids)
        answer = _answer(self._send({'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params}), request_id)
        if answer.get('error'):
            raise McpError(answer['error'].get('message') or f'El servidor MCP rechazó «{method}».')
        return answer.get('result') or {}


def _answer(response: httpx.Response, request_id: int) -> dict:
    """What the server answered to that request: plain JSON, or one of the events of a stream (which also brings the
    server's own notifications)."""
    found = []
    if response.headers.get('content-type', '').startswith('text/event-stream'):
        for event in response.text.replace('\r\n', '\n').split('\n\n'):
            data = '\n'.join(line[5:].lstrip() for line in event.split('\n') if line.startswith('data:'))
            try:
                found.append(json.loads(data))
            except ValueError:
                continue
    else:
        try:
            body = response.json()
        except ValueError as exc:
            raise McpError('Lo que respondió no es un servidor MCP: revisa la dirección.') from exc
        found = body if isinstance(body, list) else [body]
    answer = next((m for m in found if isinstance(m, dict) and m.get('id') == request_id), None)
    if answer is None:
        raise McpError('El servidor MCP no contestó lo que se le pidió.')
    return answer
