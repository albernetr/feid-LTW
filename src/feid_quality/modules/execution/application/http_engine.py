"""The HTTP engine: resolves one request (variables, secrets, authentication, enrichment), sends it and evaluates
the answer. It stores nothing: what to keep, and where, is decided by whoever asked for the run (ADR B of E6.3:
one engine, two destinations).

Everything outside the request goes through ports, so the engine runs the same from a capability
or a test: the HTTP transport, secrets, built-in and dynamic values ({{seq}}, {{seq:name}}, {{random:set.column}}) and the
token renewal of the environment's authentication."""
from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

from ..domain.enrichment import apply_enrichment
from ..domain.evaluation import check_assertions, run_extractions
from ..domain.http import HttpRequest, HttpResponse, TransportFailure
from ..domain.urls import apply_path_parameters
from ..domain.variables import find_unresolved, is_dynamic, redact_headers, substitute

__all__ = ['HttpSender', 'HttpTransport', 'HttpPorts', 'HttpOutcome', 'run_http', 'dynamic_values']

BODY_LIMIT = 50000


class HttpSender(Protocol):
    def send(self, request: HttpRequest) -> HttpResponse: ...


class HttpTransport(Protocol):
    def session(self, timeout: float, verify: bool = True) -> AbstractContextManager[HttpSender]:
        """One client for a request and its possible retry. Raises TransportFailure when nothing answers."""


@dataclass(frozen=True)
class HttpPorts:
    transport: HttpTransport
    resolve_secret: Callable[[str], str | None]
    builtin_variables: Callable[[], dict] = dict                       # now_*, uuid: lowest precedence
    resolve_dynamic: Callable[[str, str | None], Any] = lambda name, project_id: None
    needs_refresh: Callable[[dict], bool] = lambda environment: False
    refresh: Callable[[dict, dict], None] = lambda environment, variables: None
    attachment: Callable[[str], dict | None] = lambda attachment_id: None    # {filename, content_type, content}
    max_request_bytes: int | None = None                                     # of a multipart body, all together


@dataclass
class HttpOutcome:
    """What happened, in the shape the history has always used (status passed | failed | error)."""
    fields: dict
    secrets_used: set = field(default_factory=set)

    @property
    def status(self) -> str:
        return self.fields['status']


def _bounded(value, limit=BODY_LIMIT):
    """JSON bodies are kept as sent (so the history shows what left); oversized ones are truncated."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= limit else text[:limit] + '…[truncado]'


def _sources(technical: dict, environment: dict, enrich) -> Iterator:
    """Everything of the request where a {{variable}} may be written."""
    yield from (environment.get('base_url', ''), technical.get('path', ''), technical.get('headers', {}),
                technical.get('body'), technical.get('query', {}), technical.get('path_params', {}))
    for op in enrich or []:
        source = op.get('source') or {}
        if source.get('type') in ('literal', 'template'):
            yield source.get('value')
        elif source.get('type') == 'var':
            yield '{{' + str(source.get('name') or '') + '}}'


def dynamic_values(sources, values: dict, resolve: Callable[[str], Any]) -> dict:
    """The values of {{seq}}, {{seq:name}} and {{random:set.column}} that `sources` use and nobody gave: each one is
    resolved once, so a sequence advances only for who uses it."""
    found = {}
    for name in find_unresolved(*sources):
        if is_dynamic(name) and name not in values:
            value = resolve(name)
            if value is not None:
                found[name] = value
    return found


def run_http(technical: dict, environment: dict, ports: HttpPorts, *, variables: dict | None = None,
             context: dict | None = None, enrich=None, project_id: str | None = None) -> HttpOutcome:
    """Variable precedence (low -> high): built-in values, the environment, the request's own variables, the
    caller's (a flow or a chained step). `context`/`enrich`: answers of earlier steps of a flow and the rules that
    change THIS request, applied after substitution; a failing rule stops before anything is sent."""
    values = {**ports.builtin_variables(), **(environment.get('variables') or {}), **(technical.get('variables') or {}),
              **(variables or {})}
    secrets: set = set()
    try:
        owner = project_id or environment.get('project_id')
        values.update(dynamic_values(_sources(technical, environment, enrich), values,
                                     lambda name: ports.resolve_dynamic(name, owner)))
        resolve = ports.resolve_secret
        base = substitute(environment.get('base_url', ''), values, secrets, resolve).rstrip('/')
        path = substitute(technical.get('path', ''), values, secrets, resolve)
        headers = substitute(technical.get('headers') or {}, values, secrets, resolve)
        body = substitute(technical.get('body'), values, secrets, resolve)
        query = substitute(technical.get('query') or {}, values, secrets, resolve)
        path_params = substitute(technical.get('path_params') or {}, values, secrets, resolve)
        missing = find_unresolved(base, path, headers, body, query, path_params)
        if missing:
            raise ValueError('Variables sin resolver: ' + ', '.join(missing))
        path = apply_path_parameters(path, path_params)     # /users/:id: a segment without a value stops here
        enriched = []
        if enrich:
            request = {'path': path, 'headers': dict(headers), 'query': dict(query or {}), 'body': copy.deepcopy(body)}
            enriched, _ = apply_enrichment(request, enrich, context or {}, values, strict=True,
                                           resolve_secret=resolve, secrets_used=secrets)
            path, headers, query, body = request['path'], request['headers'], request['query'], request['body']
        url = base + ('/' if not path.startswith('/') else '') + path
        parsed = urlparse(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('URL de destino inválida.')
        sent = dict(headers)   # authentication is added to it
        outgoing = _with_files(body, ports) if technical.get('body_mode') == 'multipart' else body
        response = _send(technical, environment, ports, values, secrets, url, sent, query, outgoing)
        duration_ms = round(response.elapsed_ms, 2)
        assertions = check_assertions(response, technical.get('assertions') or [], duration_ms)
        extracted, extract_errors = run_extractions(response, technical.get('extract'))
        ok = bool(assertions) and all(x['passed'] for x in assertions) and not extract_errors
        fields = {'status': 'passed' if ok else 'failed', 'http_status': response.status_code,
                  'duration_ms': duration_ms, 'assertions': assertions, 'extracted': extracted,
                  'request': {'method': technical['method'], 'url': url, 'headers': redact_headers(sent), 'query': query,
                              'body': _bounded(body),
                              **({'verify_tls': False} if technical.get('verify_tls') is False else {}),
                              **({'body_mode': technical['body_mode']} if technical.get('body_mode') else {})},
                  'enriched': enriched,
                  'response': {'headers': redact_headers(dict(response.headers)), 'body': response.text[:BODY_LIMIT],
                               'size': len(response.text)}}
        if response.redirects:     # followed on purpose: each hop stays in the history, the evidence and the brief
            fields['response'].update(redirects=[dict(hop) for hop in response.redirects], final_url=response.final_url)
        if extract_errors:
            fields['error'] = '; '.join(extract_errors)[:500]
    except Exception as exc:
        fields = {'status': 'error', 'error': str(exc)[:500],
                  'error_type': exc.kind if isinstance(exc, TransportFailure) else type(exc).__name__,
                  'network_error': isinstance(exc, TransportFailure)}
    return HttpOutcome(fields, secrets)


def _with_files(parts, ports: HttpPorts) -> list:
    """The multipart parts with the content of their files: a test keeps only their reference (and so does the
    history). A file that no longer exists, or a body over the limit, stops before anything is sent."""
    resolved, total = [], 0
    for part in parts or []:
        if part.get('attachment_id'):
            file = ports.attachment(part['attachment_id'])
            if file is None:
                raise ValueError(f'El archivo de «{part.get("name", "")}» ({part.get("filename") or "sin nombre"}) '
                                 'ya no existe: vuelve a adjuntarlo')
            total += len(file['content'])
            part = {**part, 'file': file}
        else:
            total += len(str(part.get('value', '')).encode('utf-8'))
        resolved.append(part)
    if ports.max_request_bytes is not None and total > ports.max_request_bytes:
        mb = 1024 * 1024
        raise ValueError(f'La petición pesa {total / mb:.1f} MB y el límite es {ports.max_request_bytes / mb:g} MB '
                         '(Configuraciones → Límites)')
    return resolved


def _send(technical, environment, ports, values, secrets, url, headers, query, body) -> HttpResponse:
    auth = environment.get('auth') or {'type': 'none'}
    kind = auth.get('type', 'none')
    secret_name = auth.get('secret') or auth.get('env_var', '')
    auto_refresh = False
    if kind in ('bearer', 'api_key'):
        auto_refresh = bool(auth.get('refresh')) and auth['refresh'].get('enabled', True)
        if auto_refresh and ports.needs_refresh(environment):
            try:
                ports.refresh(environment, values)
            except Exception as exc:
                raise ValueError(f'No se pudo actualizar el token: {exc}')
        token = ports.resolve_secret(secret_name) if secret_name else None
        if not token:
            raise ValueError('Falta el secreto/variable de entorno de autenticación.')
        secrets.add(token)
        _authenticate(headers, kind, auth, token)
    elif kind != 'none':
        raise ValueError('Autenticación no soportada en esta versión.')
    verify = technical.get('verify_tls', True) is not False
    with ports.transport.session(timeout=technical.get('timeout', 20), **({} if verify else {'verify': False})) as sender:
        follow = bool(technical.get('follow_redirects'))
        mode = technical.get('body_mode') or 'json'
        request = HttpRequest(technical['method'], url, headers, query or {}, body, technical.get('timeout', 20), follow,
                              body_mode=mode)
        response = sender.send(request)
        if response.status_code == 401 and kind in ('bearer', 'api_key') and auto_refresh:
            try:
                ports.refresh(environment, values)
                retried = ports.resolve_secret(secret_name)
            except Exception:
                retried = None
            if retried:
                secrets.add(retried)
                _authenticate(headers, kind, auth, retried)
                response = sender.send(HttpRequest(technical['method'], url, headers, query or {}, body,
                                                   technical.get('timeout', 20), follow, body_mode=mode))
    return response


def _authenticate(headers: dict, kind: str, auth: dict, token: str) -> None:
    if kind == 'bearer':
        headers['Authorization'] = f'Bearer {token}'
    else:
        headers[auth.get('header', 'X-API-Key')] = token
