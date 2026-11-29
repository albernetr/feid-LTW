"""Sending one request from the workbench (CR-3): where it goes (an environment and a path, or a full URL with a
transient target), the technical step it becomes, the key that identifies it (method + absolute URL) and what the
person reads of the answer. The engine is `http_engine.run_http`."""
from __future__ import annotations

import copy
import json
import random
from typing import Callable, Protocol
from urllib.parse import parse_qsl, urlsplit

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


def technical_of(request: dict, path: str) -> dict:
    """The request as the technical step of an HTTP test: its path without the query (which joins the query
    fields), its body parsed as JSON."""
    path, _, qs = path.partition('?')
    query = dict(request.get('query') or {})
    query.update(dict(parse_qsl(qs, keep_blank_values=True)))
    body_text = (request.get('body') or '').strip()
    try:
        body = json.loads(body_text) if body_text else None
    except ValueError as exc:
        raise InvalidValue(f'El body no es JSON válido: {exc}')
    return {'method': request['method'], 'path': path, 'query': query, 'body': body,
            'headers': dict(request.get('headers') or {}), 'variables': dict(request.get('variables') or {}),
            'assertions': copy.deepcopy(request.get('assertions') or []),
            'extract': copy.deepcopy(request.get('extract') or []), 'timeout': request.get('timeout') or 20,
            'chat': copy.deepcopy(request.get('chat'))}


def request_key(method: str, environment: dict, path: str) -> str:
    return f'{method} {environment["base_url"].rstrip("/")}{path.partition("?")[0]}'


def result_of(fields: dict, body_limit: int) -> dict:
    """What the workbench shows of an answer: status, timing, headers, body (clipped to what its history keeps)
    and each check."""
    response = fields.get('response') or {}
    body = response.get('body', '')
    return {'status': fields.get('status'), 'http_status': fields.get('http_status'),
            'duration_ms': fields.get('duration_ms'), 'error': fields.get('error'),
            'headers': response.get('headers') or {}, 'body': body[:body_limit], 'size': len(body),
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
    def next_sequence(self) -> int:
        """The installation's {{seq}}: one more on every send."""

    def next_named_sequence(self, name: str) -> int:
        """{{seq:name}}: where that name was left, plus one."""

    def dataset_rows(self, name: str, project_id: str | None) -> list[dict]:
        """The rows of the project's dataset with that name (ignoring capitalization), or []."""


def builtin_values(now, new_id: Callable[[], str], next_sequence: Callable[[], int]) -> dict:
    """Values nobody writes by hand: the date and time now, a unique id and the sequence. Lowest precedence."""
    return {'now_date': now.strftime('%Y-%m-%d'), 'now_time': now.strftime('%H:%M:%S'), 'now_iso': now.isoformat(),
            'now_epoch': str(int(now.timestamp())), 'uuid': new_id(), 'seq': str(next_sequence())}


def resolve_dynamic(name: str, project_id: str | None, ports: DynamicPorts, choose=random.choice):
    """{{seq:name}} and {{random:set.column}}."""
    if name.startswith('seq:'):
        sequence = name[4:].strip()
        if not sequence:   # inside the engine: a ValueError makes the send an error, never a crash
            raise ValueError('El consecutivo con nombre necesita un nombre: {{seq:nombre}}')
        return str(ports.next_named_sequence(sequence))
    dataset, _, column = name[len('random:'):].strip().partition('.')
    rows = ports.dataset_rows(dataset.strip(), project_id)
    if not rows:
        return None
    row = choose(rows)
    column = column.strip()
    if column:
        return row.get(column)
    return next(iter(row.values())) if len(row) == 1 else None


def placeholders(technical: dict, environment: dict) -> tuple[list[str], list[str]]:
    """({{variables}} the request uses that have a value — its own or its environment's —, the ones without)."""
    names = find_unresolved(technical['path'], technical['headers'], technical['query'], technical['body'])
    names = [n for n in names if not n.startswith('secret:') and not n.startswith('@')]
    defined = {**(environment.get('variables') or {}), **technical['variables']}
    return [n for n in names if n in defined], [n for n in names if n not in defined]
