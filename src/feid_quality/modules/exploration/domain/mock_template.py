"""Templates in what a mock answers (WB-23): a scenario step's body may take values from the request that came in —
`{{query.tenant}}`, `{{header.x-role}}`, `{{path.dataset_id}}`, `{{body.user.name}}`, `{{body}}` — or make one up:
`{{uuid}}`, `{{now}}`, `{{timestamp}}`. `{{query.tenant|anónimo}}` says what to put when the request has none. A body that
looks like JSON gets the values escaped as strings, so a quote in the request cannot break the answer. Pure."""
from __future__ import annotations

import datetime as dt
import json
import re
import uuid

from feid_quality.shared_kernel.errors import InvalidValue

PLACEHOLDER = re.compile(r'\{\{\s*([^{}]*?)\s*\}\}')
GENERATORS = ('uuid', 'now', 'timestamp')
_SOURCE = re.compile(r'^(query|header|path|body)(.*)$', re.S)


def json_at(document, path: str):
    """(found, value) of '$.a.b[0].c' in a parsed JSON document."""
    current = document
    for name, index in re.findall(r'\.([^.\[\]]+)|\[(\d+)\]', path[1:] if path.startswith('$') else path):
        try:
            current = current[name] if name else current[int(index)]
        except (KeyError, IndexError, TypeError):
            return False, None
    return True, current


def text_of(value) -> str:
    """How a JSON value is compared and written: structures as JSON, booleans and null as JSON words."""
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else 'null' if value is None else \
        str(value).lower() if isinstance(value, bool) else str(value)


def _parse(expression: str) -> tuple[str, str, str | None]:
    """(source, what, default) of the inside of a placeholder; InvalidValue when it is not one."""
    name, bar, default = expression.partition('|')
    name = name.strip()
    if name in GENERATORS:
        return name, '', default if bar else None
    found = _SOURCE.match(name)
    if not found:
        raise InvalidValue(f'«{{{{{expression}}}}}» no es una plantilla conocida (query.x, header.x, path.x, body.a.b, uuid, now, timestamp)')
    source, rest = found.groups()
    if source == 'body':
        if rest and not rest.startswith(('.', '[')):
            raise InvalidValue(f'«{{{{{expression}}}}}»: el campo del cuerpo se escribe body.a.b o body[0].a')
        return source, rest, default if bar else None
    if not rest.startswith('.') or len(rest) < 2:
        raise InvalidValue(f'«{{{{{expression}}}}}»: falta el nombre ({source}.nombre)')
    return source, rest[1:], default if bar else None


def check(body: str) -> None:
    """Every placeholder of a body is one this knows."""
    for found in PLACEHOLDER.finditer(body or ''):
        _parse(found.group(1))


def render(body: str, *, query: dict, headers: dict, body_text: str, path: dict, now: dt.datetime | None = None) -> str:
    """The body with every placeholder replaced; what the request lacks becomes its default, or nothing."""
    jsonish = (body or '').lstrip()[:1] in ('{', '[')
    when = now or dt.datetime.now(dt.timezone.utc)
    parsed_body = None
    if body_text and '{{' in body:
        try:
            parsed_body = json.loads(body_text)
        except ValueError:
            parsed_body = None

    def value_of(source: str, what: str):
        if source == 'uuid':
            return True, str(uuid.uuid4())
        if source == 'now':
            return True, when.strftime('%Y-%m-%dT%H:%M:%SZ')
        if source == 'timestamp':
            return True, str(int(when.timestamp()))
        if source == 'query':
            return what in query, query.get(what)
        if source == 'header':
            return what.lower() in headers, headers.get(what.lower())
        if source == 'path':
            return what in path, path.get(what)
        if not what:
            return bool(body_text), body_text
        return json_at(parsed_body, what) if parsed_body is not None else (False, None)

    def replace(match: re.Match) -> str:
        source, what, default = _parse(match.group(1))
        found, value = value_of(source, what)
        if not found or value is None and source != 'body':
            return default or ''
        text = text_of(value)
        return text if isinstance(value, (dict, list)) or not jsonish else json.dumps(text, ensure_ascii=False)[1:-1]
    return PLACEHOLDER.sub(replace, body or '')
