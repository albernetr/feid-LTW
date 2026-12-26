"""Sending one request from the workbench (CR-3): where it goes (an environment and a path, or a full URL with a
transient target), the technical step it becomes, the key that identifies it (method + absolute URL) and what the
person reads of the answer. The engine is `http_engine.run_http`."""
from __future__ import annotations

import copy
import datetime as dt
import json
from typing import Callable, Protocol
from urllib.parse import parse_qsl, urlsplit

from feid_quality.shared_kernel.auth import clean_auth
from feid_quality.shared_kernel.errors import InvalidValue

from ..domain.json_paths import json_diff
from ..domain.urls import normalize_url, split_url
from ..domain.variables import find_unresolved

TRANSIENT_ID = 'espacio-de-trabajo'


def current_url(raw: str, scheme: str, has_environment: bool) -> str:
    """What the person typed, with the protocol added when it is a bare host and no environment is chosen."""
    raw = (raw or '').strip()
    if not raw or raw.startswith(('http://', 'https://', '/')) or has_environment:   # a path is never a host
        return raw
    try:
        return normalize_url(raw, scheme or 'https')
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc


def resolve_target(raw: str, scheme: str, environment: dict | None) -> tuple[dict, str]:
    """(environment, path). Without an environment a transient one is derived from a full URL (nothing is saved)."""
    url = current_url(raw, scheme, environment is not None)
    if not url:
        raise InvalidValue('Escribe la URL o una ruta')
    if url.startswith(('http://', 'https://')):
        try:
            origin, path = split_url(url)
        except ValueError as exc:
            raise InvalidValue(str(exc)) from exc
        if environment is not None and environment['base_url'].rstrip('/') != origin:
            raise InvalidValue(f'La URL no pertenece al ambiente «{environment["name"]}» ({environment["base_url"]})')
        if environment is None:
            environment = {'id': TRANSIENT_ID, 'name': urlsplit(origin).netloc, 'base_url': origin,
                           'auth': {'type': 'none'}, 'variables': {}}
        return environment, path
    if environment is None:
        raise InvalidValue('Con «URL completa» escribe una URL http(s) completa, o elige un ambiente y usa una ruta')
    return environment, url if url.startswith('/') else '/' + url


def _body_of(mode: str, request: dict):
    """The body of a request as the technical step keeps it, by its kind."""
    if mode == 'json':
        text = (request.get('body') or '').strip()
        try:
            return json.loads(text) if text else None
        except ValueError as exc:
            raise InvalidValue(f'El body no es JSON válido: {exc}')
    if mode in ('text', 'xml'):
        return request.get('body') or None
    if mode == 'form':
        return dict(request.get('body_form') or {}) or None
    if mode == 'multipart':
        return [dict(part) for part in request.get('body_parts') or [] if str(part.get('name') or '').strip()] or None
    if mode == 'graphql':
        graphql = request.get('graphql') or {}
        variables = (graphql.get('variables') or '').strip()
        try:
            parsed = json.loads(variables) if variables else {}
        except ValueError as exc:
            raise InvalidValue(f'Las variables de GraphQL no son JSON válido: {exc}')
        return {'query': graphql.get('query') or '', 'variables': parsed}
    return None


def technical_of(request: dict, path: str) -> dict:
    """The request as the technical step of an HTTP test: its path without the query (which joins the query
    fields), its body parsed as JSON."""
    path, _, qs = path.partition('?')
    query = dict(request.get('query') or {})
    query.update(dict(parse_qsl(qs, keep_blank_values=True)))
    mode = request.get('body_mode') or 'json'
    body = _body_of(mode, request)
    return {'method': request['method'], 'path': path, 'query': query, 'body': body,
            'headers': dict(request.get('headers') or {}), 'variables': dict(request.get('variables') or {}),
            'assertions': copy.deepcopy(request.get('assertions') or []),
            'extract': copy.deepcopy(request.get('extract') or []), 'timeout': request.get('timeout') or 20,
            'chat': copy.deepcopy(request.get('chat')),
            **({'follow_redirects': True} if request.get('follow_redirects') else {}),
            **({'descriptions': copy.deepcopy(request['descriptions'])} if request.get('descriptions') else {}),
            **({'disabled': copy.deepcopy(request['disabled'])} if request.get('disabled') else {}),
            **({'path_params': dict(request['path_params'])} if request.get('path_params') else {}),
            **({'verify_tls': False} if request.get('verify_tls') is False else {}),
            **({'body_mode': mode} if mode != 'json' else {}),
            **({'auth': auth} if (auth := clean_auth(request.get('auth'), inheritable=True))['type'] != 'inherit' else {})}


def request_key(method: str, environment: dict, path: str) -> str:
    return f'{method} {environment["base_url"].rstrip("/")}{path.partition("?")[0]}'


def result_of(fields: dict, body_limit: int) -> dict:
    """What the workbench shows of an answer: status, timing, headers, body (clipped to what its history keeps)
    and each check."""
    response = fields.get('response') or {}
    body = response.get('body', '')
    return {'status': fields.get('status'), 'http_status': fields.get('http_status'),
            'duration_ms': fields.get('duration_ms'), 'error': fields.get('error'),
            'headers': response.get('headers') or {}, 'body': body[:body_limit], 'size': response.get('size', len(body)),
            'redirects': response.get('redirects') or [], 'final_url': response.get('final_url') or '',
            'timeline': response.get('timeline') or [],
            'cookies_sent': (fields.get('request') or {}).get('cookies') or [],
            'set_cookies': response.get('set_cookies') or [],
            'tls_unverified': (fields.get('request') or {}).get('verify_tls') is False,
            'assertions': [{'passed': a['passed'], 'actual': a['actual'], 'rule': a['rule']}
                           for a in fields.get('assertions', [])]}


def body_differences(previous: str | None, current: str | None, limit: int = 30) -> list[str]:
    """What changed between two answers of the same request: JSON structurally, any other text as a whole."""
    try:
        before, after = json.loads(previous), json.loads(current)
    except (TypeError, ValueError):
        return [] if previous == current else ['El cuerpo cambió (no es JSON: no se detalla)']
    return json_diff(before, after, limit=limit)


# --------------------------------------------------------------------------- dynamic values

class DynamicPorts(Protocol):
    def take_sequence(self, name: str, project_id: str | None) -> str:
        """The next value of {{seq:name}} of the project; without a name, of the installation's {{seq}}."""

    def random_row(self, name: str, project_id: str | None) -> dict | None:
        """A row, at random, of the project's dataset with that name (ignoring capitalization); None without one."""


BUILTIN_VARIABLES = {'now_date': 'fecha de hoy', 'now_time': 'hora actual', 'now_iso': 'fecha y hora, ISO 8601',
                     'now_epoch': 'segundos desde 1970', 'uuid': 'identificador único', 'seq': 'consecutivo global'}


def builtin_values(now, new_id: Callable[[], str]) -> dict:
    """Values nobody writes by hand: the date and time now and a unique id (the sequences are taken only by who uses
    them: `resolve_dynamic`). Lowest precedence. The date and the time are those of this machine (`now_iso` says its
    offset): «today» for whoever runs it, not in UTC."""
    if now.tzinfo is None:          # a naive moment is UTC
        now = now.replace(tzinfo=dt.timezone.utc)
    now = now.astimezone()
    return {'now_date': now.strftime('%Y-%m-%d'), 'now_time': now.strftime('%H:%M:%S'), 'now_iso': now.isoformat(),
            'now_epoch': str(int(now.timestamp())), 'uuid': new_id()}


def _random_parts(name: str):
    """(dataset, column) that `random:set.column` may mean, as a name may hold dots: the whole of it, with no column,
    first; then the longest dataset."""
    name = name[len('random:'):].strip()
    yield name, None
    for index in range(len(name) - 1, 0, -1):
        if name[index] == '.':
            yield name[:index].strip(), name[index + 1:].strip()


def random_names(value) -> set[tuple[str, str | None]]:
    """The (dataset, column) the {{random:…}} written anywhere inside `value` may mean."""
    return {part for name in find_unresolved(value) if name.startswith('random:') for part in _random_parts(name)}


def resolve_dynamic(name: str, project_id: str | None, ports: DynamicPorts):
    """{{seq}}, {{seq:name}} and {{random:set.column}}."""
    if name == 'seq':
        return ports.take_sequence('', project_id)
    if name.startswith('seq:'):
        sequence = name[4:].strip()
        if not sequence:   # inside the engine: a ValueError makes the send an error, never a crash
            raise ValueError('El consecutivo con nombre necesita un nombre: {{seq:nombre}}')
        return ports.take_sequence(sequence, project_id)
    for dataset, column in _random_parts(name):
        row = ports.random_row(dataset, project_id)
        if row is not None and (column in row if column else len(row) == 1):
            return row[column] if column else next(iter(row.values()))
    return None


def placeholders(technical: dict, environment: dict, has_rows: Callable[[str], bool],
                 collection_variables: dict | None = None) -> dict[str, list[str]]:
    """The {{variables}} the request uses: `defined` (a value of its own or of its environment), `automatic` (worked
    out on every send) and `missing`. `has_rows`: whether a {{random:set.column}} has where to take its value from."""
    names = find_unresolved(technical['path'], technical['headers'], technical['query'], technical['body'])
    names = [n for n in names if not n.startswith('secret:') and not n.startswith('@')]
    given = {**(environment.get('variables') or {}), **(collection_variables or {}), **technical['variables']}
    defined = [n for n in names if n in given]
    automatic = [n for n in names if n not in given and (
        n in BUILTIN_VARIABLES or n.startswith('seq:') and n[4:].strip() or n.startswith('random:') and has_rows(n))]
    return {'defined': defined, 'automatic': automatic,
            'missing': [n for n in names if n not in defined and n not in automatic]}
