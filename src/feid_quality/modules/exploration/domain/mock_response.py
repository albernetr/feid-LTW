"""What a mock answers (WB-23). Pure: the contract's operations, a pinned response or an observed sample come in, and
the answer goes out. Where each one is stored is the capability's business.

Preference, from the most to the least a person decided: a response pinned in a collection (someone chose it), the last
good sample the Observador saw (what the component really did), and what the contract declares (an example, or one made
from the response schema)."""
from __future__ import annotations

import dataclasses
import json
import re
from urllib.parse import urlsplit

from .interfaces import template_regex
from .mock import step_answer_body

MAX_DEPTH = 8
FORMATS = {'date-time': '2026-01-01T00:00:00Z', 'date': '2026-01-01', 'time': '00:00:00', 'uuid': '00000000-0000-4000-8000-000000000000',
           'email': 'user@example.com', 'uri': 'https://example.com', 'url': 'https://example.com', 'hostname': 'example.com',
           'ipv4': '127.0.0.1', 'ipv6': '::1', 'byte': 'c3RyaW5n', 'password': '***'}
SOURCES = ('rule', 'pinned', 'observed', 'contract')


@dataclasses.dataclass(frozen=True)
class Answer:
    status: int
    content_type: str
    body: str
    source: str                  # pinned | observed | contract | none
    note: str = ''


# --------------------------------------------------------------------------- which operation

def base_paths(servers) -> list[str]:
    """The path a contract's servers add before every route ('https://x.com/api/v1' -> '/api/v1')."""
    found = []
    for server in servers or []:
        url = (server or {}).get('url') or ''
        if '{' in url:
            continue
        path = (urlsplit(url).path if '://' in url else url).rstrip('/')
        if path and path not in found:
            found.append(path)
    return found


def request_path(path: str, servers=()) -> list[str]:
    """The request path as typed and, when it starts with a server's base path, without it."""
    path = urlsplit(path).path or '/'
    return [path, *(path[len(base):] or '/' for base in base_paths(servers) if path == base or path.startswith(base + '/'))]


def match_operation(operations, method: str, path: str, servers=()) -> tuple[dict, str] | None:
    """(operation, its template) the request is about; the most literal template wins over '/users/{id}'."""
    method = (method or '').upper()
    candidates = [op for op in operations or [] if (op.get('method') or '').upper() == method and op.get('path')]
    for candidate_path in request_path(path, servers):
        for op in sorted(candidates, key=lambda o: (o['path'].count('{'), -len(o['path']))):
            if template_regex(op['path']).match(candidate_path):
                return op, op['path']
    return None


def path_values(template: str, path: str, servers=()) -> dict:
    """{'dataset_id': 'DST-0001'} for '/datasets/{dataset_id}' asked as '/datasets/DST-0001'."""
    parts = template.strip('/').split('/')
    for candidate in request_path(path, servers):
        if template_regex(template).match(candidate):
            segments = candidate.strip('/').split('/')
            return {part[1:-1]: segment for part, segment in zip(parts, segments) if re.fullmatch(r'\{[^/]+\}', part)}
    return {}


def known_routes(operations) -> list[str]:
    return sorted(f'{(op.get("method") or "").upper()} {op.get("path")}' for op in operations or [] if op.get('path'))


# --------------------------------------------------------------------------- from the contract

def example_from_schema(schema, depth: int = 0):
    """A value that satisfies a JSON Schema as far as it says: its own example, default or first enum value, else made
    from its type (objects with every property, arrays with one element)."""
    if not isinstance(schema, dict) or depth > MAX_DEPTH or 'x-ltw-recursive' in schema:
        return None
    for key in ('example', 'default', 'const'):
        if key in schema:
            return schema[key]
    if schema.get('enum'):
        return schema['enum'][0]
    for key in ('oneOf', 'anyOf'):
        if schema.get(key):
            return example_from_schema(schema[key][0], depth + 1)
    if schema.get('allOf'):
        merged: dict = {}
        for part in schema['allOf']:
            part_value = example_from_schema(part, depth + 1)
            if isinstance(part_value, dict):
                merged.update(part_value)
            elif part_value is not None:
                return part_value
        return merged
    kind = schema.get('type')
    if isinstance(kind, list):
        kind = next((k for k in kind if k != 'null'), None)
    if kind is None:
        kind = 'object' if schema.get('properties') else 'array' if schema.get('items') else None
    if kind == 'object':
        return {name: example_from_schema(sub, depth + 1) for name, sub in (schema.get('properties') or {}).items()}
    if kind == 'array':
        item = example_from_schema(schema.get('items') or {}, depth + 1)
        return [] if item is None and not schema.get('items') else [item]
    if kind == 'string':
        return FORMATS.get(schema.get('format'), 'string')
    if kind in ('integer', 'number'):
        low = schema.get('minimum')
        return low if isinstance(low, (int, float)) and low > 0 else 0
    if kind == 'boolean':
        return True
    return None


def declared_statuses(operation: dict) -> list[int]:
    return sorted(int(code) for code in (operation.get('responses') or {}) if str(code).isdigit())


def _media(response: dict) -> tuple[str, dict] | None:
    """(content type, its description) the answer prefers: JSON first. Swagger 2 has no `content`: its schema is JSON."""
    content = response.get('content') or {}
    if content:
        pick = next((m for m in content if m == 'application/json'), None) or next((m for m in content if 'json' in m), None) \
            or next(iter(content))
        return pick, content[pick] if isinstance(content[pick], dict) else {}
    if response.get('schema') or response.get('examples'):
        return 'application/json', {'schema': response.get('schema'), 'examples': response.get('examples')}
    return None


def _declared_example(media_type: str, media: dict):
    """(found, value): an example the contract writes out."""
    if 'example' in media:
        return True, media['example']
    examples = media.get('examples')
    if isinstance(examples, dict) and examples:
        first = next(iter(examples.values()))
        if media_type in examples:                              # Swagger 2: {mime: value}
            return True, examples[media_type]
        return True, first.get('value') if isinstance(first, dict) and 'value' in first else first
    return False, None


def contract_answer(operation: dict, status: int | None = None) -> Answer | None:
    """What the contract says the operation answers: `status` if given (None when it does not declare it), else its
    first success. A response without a body schema answers its status and nothing else."""
    declared = declared_statuses(operation)
    if status is None:
        status = next((s for s in declared if 200 <= s < 300), None)
        if status is None:
            status = 200
    elif status not in declared:
        return None
    response = (operation.get('responses') or {}).get(str(status)) or (operation.get('responses') or {}).get('default') or {}
    media = _media(response) if isinstance(response, dict) else None
    if media is None:
        return Answer(status, 'application/json', '', 'contract', 'El contrato no declara cuerpo para este código')
    media_type, description = media
    found, value = _declared_example(media_type, description)
    note = 'Ejemplo escrito en el contrato'
    if not found:
        value, note = example_from_schema(description.get('schema')), 'Armada con el esquema del contrato'
    if isinstance(value, str) and 'json' not in media_type:
        return Answer(status, media_type, value, 'contract', note)
    return Answer(status, media_type, json.dumps(value, ensure_ascii=False), 'contract', note)


# --------------------------------------------------------------------------- from what a person pinned or the Observador saw

def _json_or_text(body) -> str:
    return body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)


def request_template_path(url: str) -> str:
    """The path of a saved request's address: without the server ('https://x/a/b?c=1', '{{base}}/a/b' -> '/a/b'),
    with its ':id' parameters as '{id}'."""
    text = (url or '').strip()
    text = re.sub(r'^\{\{[^}]*\}\}', '', text)
    text = re.sub(r'^[a-z][a-z0-9+.-]*://[^/?#]*', '', text, flags=re.I)
    path = urlsplit(text).path or '/'
    return re.sub(r'/:([A-Za-z_]\w*)', r'/{\1}', path if path.startswith('/') else '/' + path)


def pinned_answer(item_request: dict, response: dict, summary: dict, method: str, template: str) -> Answer | None:
    """The answer a collection item pins, if it is that request (same method, the route of the operation)."""
    if (item_request.get('kind') or 'api') != 'api' or (item_request.get('method') or '').upper() != method.upper():
        return None
    path = request_template_path(item_request.get('url') or '')
    if path != template and not template_regex(template).match(path):
        return None
    status = summary.get('http_status')
    if not isinstance(status, int) or not response:
        return None
    headers = {k.lower(): v for k, v in (response.get('headers') or {}).items()}
    return Answer(status, headers.get('content-type') or 'application/json', response.get('body') or '', 'pinned',
                  'Respuesta fijada en una colección')


def observed_answer(samples: list[dict]) -> Answer | None:
    """The last sample that answered well with JSON; failing that, the last one with JSON."""
    usable = [s for s in samples or [] if s.get('response') is not None]
    good = [s for s in usable if isinstance(s.get('status'), int) and 200 <= s['status'] < 300]
    chosen = (good or usable or [None])[-1]
    if chosen is None:
        return None
    return Answer(int(chosen['status']), 'application/json', _json_or_text(chosen['response']), 'observed',
                  'Última muestra observada (los valores sensibles vienen tapados)')


def rule_answer(operation: dict, step: dict) -> Answer:
    """What a scenario step answers: its own body if it wrote one, else what the contract declares for its code."""
    status, body = step['status'], step.get('body')
    if body is not None:
        content_type, text = step_answer_body(body)
        return Answer(status, content_type, text, 'rule', 'Escenario')
    declared = contract_answer(operation, status)
    return Answer(status, declared.content_type if declared else 'application/json', declared.body if declared else '', 'rule',
                  'Escenario (el cuerpo es el que el contrato declara para ese código)')
