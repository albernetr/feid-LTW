"""What an observed interface learns from one request and its response (CR-6, for CR-16): the shape of its JSON
(fields, types, how often they come, a few examples), its status codes and query parameters, its last samples and,
once a baseline was frozen, what drifted from it. Sensitive values are masked before anything is kept. Pure: the
interface document comes in and goes out; who stores it is the application's business."""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qsl

from .interfaces import interface_id, normalize_path

SENSITIVE_KEY = re.compile(r'pass(word|wd)?|secret|token|authorization|api[_-]?key|cookie|credential|session', re.I)
MAX_ITEMS = 50          # array elements inspected per observation
MAX_SAMPLES = 5
MAX_EXAMPLES = 3
SAMPLE_LIMIT = 20000


def mask(value, key=''):
    """Deep copy with the values of sensitive keys replaced by '***'."""
    if SENSITIVE_KEY.search(key or '') and value not in (None, ''):
        return '***'
    if isinstance(value, dict):
        return {k: mask(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v, key) for v in value]
    return value


def type_name(value) -> str:
    if isinstance(value, bool):
        return 'boolean'
    if isinstance(value, int):
        return 'integer'
    if isinstance(value, float):
        return 'number'
    if isinstance(value, str):
        return 'string'
    if value is None:
        return 'null'
    return 'object' if isinstance(value, dict) else 'array'


def path_segment(key) -> str:
    return f'.{key}' if re.fullmatch(r'[A-Za-z_][\w-]*', str(key)) else f"['{key}']"


def parent_path(path: str) -> str | None:
    if path == '$':
        return None
    return re.sub(r"(\[\*\]|\['[^']*'\]|\.[^.\[\]]+)$", '', path) or '$'


def flatten(value) -> dict:
    """{path: {'types': {type: n}, 'n': occurrences, 'examples': [...]}} for one JSON document."""
    out: dict = {}

    def add(path, kind, example=None):
        node = out.setdefault(path, {'types': {}, 'n': 0, 'examples': []})
        node['n'] += 1
        node['types'][kind] = node['types'].get(kind, 0) + 1
        if example is not None and len(node['examples']) < MAX_EXAMPLES and example not in node['examples']:
            node['examples'].append(example)

    def walk(v, path, key):
        if isinstance(v, dict):
            add(path, 'object')
            for child_key, child in v.items():
                walk(child, path + path_segment(child_key), str(child_key))
        elif isinstance(v, list):
            add(path, 'array')
            for item in v[:MAX_ITEMS]:
                walk(item, path + '[*]', key)
        else:
            example = None if v is None else ('***' if SENSITIVE_KEY.search(key or '') and v != ''
                                              else (v[:60] if isinstance(v, str) else v))
            add(path, type_name(v), example)
    walk(value, '$', '')
    return out


def new_section() -> dict:
    return {'total': 0, 'fields': {}}


def merge_section(section: dict, flat: dict) -> None:
    """Adds one observation's flattened shape to a {'total', 'fields'} section."""
    section['total'] += 1
    for path, info in flat.items():
        node = section['fields'].setdefault(path, {'types': {}, 'count': 0, 'examples': []})
        node['count'] += info['n']
        for kind, n in info['types'].items():
            node['types'][kind] = node['types'].get(kind, 0) + n
        for example in info['examples']:
            if len(node['examples']) < MAX_EXAMPLES and example not in node['examples']:
                node['examples'].append(example)


def required_paths(section: dict) -> list[str]:
    """Paths present in every parent occurrence seen. Needs 2+ observations to mean anything."""
    fields, found = section['fields'], []
    if section['total'] < 2:
        return found
    for path, info in fields.items():
        parent = parent_path(path)
        if parent is not None and parent in fields and info['count'] == fields[parent]['count']:
            found.append(path)
    return sorted(found)


def signature(section: dict) -> list:
    return sorted([path, kind] for path, info in section['fields'].items() for kind in info['types'])


def _parse_json(text):
    if text is None or not str(text).strip():
        return 'empty', None
    try:
        return 'json', json.loads(text)
    except (TypeError, ValueError):
        return 'other', None


def _bounded(value, limit=SAMPLE_LIMIT):
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= limit else text[:limit] + '…[truncado]'


def new_interface(project_id, module, method, template, origin, now) -> dict:
    return {'id': interface_id(project_id, module, method, template), 'project_id': project_id,
            'module': module.strip(), 'method': method.upper(), 'path_template': template, 'origin': origin,
            'count': 0, 'first_seen': now, 'last_seen': now, 'statuses': {}, 'non_json': 0, 'query_params': {},
            'request': new_section(), 'responses': {}, 'samples': [], 'avg_ms': 0.0, 'baseline': None, 'drift': []}


def _drift(doc, request_flat, response_flat, status) -> list[dict]:
    base = doc['baseline']
    events = []
    if status not in base['statuses']:
        events.append({'kind': 'código HTTP nuevo', 'where': 'respuesta', 'path': '', 'detail': f'apareció el código {status}'})
    for where, flat in (('request', request_flat), (f'response {status}', response_flat)):
        if flat is None or where not in base['signature']:
            continue
        known = {tuple(item) for item in base['signature'][where]}
        known_paths = {path for path, _ in known}
        label = 'solicitud' if where == 'request' else f'respuesta {status}'
        for path, info in flat.items():
            for kind in info['types']:
                if (path, kind) not in known:
                    if path not in known_paths:
                        events.append({'kind': 'campo nuevo', 'where': label, 'path': path,
                                       'detail': f'{path} ({kind}) no estaba en la línea base'})
                    else:
                        was = sorted({k for p, k in known if p == path})
                        events.append({'kind': 'tipo distinto', 'where': label, 'path': path,
                                       'detail': f'{path}: ahora {kind}, antes {"/".join(was)}'})
        for path in base['required'].get(where, []):
            parent = parent_path(path)
            if parent in flat and flat[parent]['n'] > flat.get(path, {'n': 0})['n']:
                events.append({'kind': 'campo requerido ausente', 'where': label, 'path': path,
                               'detail': f'{path} ya no viene siempre (era obligatorio en la línea base)'})
    return events


def _register_drift(doc, event, now) -> None:
    for known in doc['drift']:
        if (known['kind'], known['where'], known['path'], known['detail']) == \
                (event['kind'], event['where'], event['path'], event['detail']):
            known['count'] += 1
            known['last_seen'] = now
            return
    doc['drift'].append({**event, 'count': 1, 'first_seen': now, 'last_seen': now})


def learn(doc: dict | None, *, project_id, module, method, path, query, request_text, status, response_text,
          duration_ms, now, templates=(), origin=None) -> dict:
    """The interface document after one more observation (a new one when `doc` is None)."""
    template = normalize_path(path, templates)
    request_kind, request_json = _parse_json(request_text)
    response_kind, response_json = _parse_json(response_text)
    doc = doc or new_interface(project_id, module, method, template, origin, now)
    if origin and not doc.get('origin'):
        doc['origin'] = origin
    doc['count'] += 1
    doc['last_seen'] = now
    doc['avg_ms'] = round(doc['avg_ms'] + (duration_ms - doc['avg_ms']) / doc['count'], 2)
    doc['statuses'][str(status)] = doc['statuses'].get(str(status), 0) + 1
    for name, _ in parse_qsl(query or '', keep_blank_values=True):
        doc['query_params'][name] = doc['query_params'].get(name, 0) + 1
    if 'other' in (request_kind, response_kind):
        doc['non_json'] += 1
    request_flat = flatten(request_json) if request_kind == 'json' else None
    response_flat = flatten(response_json) if response_kind == 'json' else None
    events = _drift(doc, request_flat, response_flat, str(status)) if doc.get('baseline') else []
    if request_flat is not None:
        merge_section(doc['request'], request_flat)
    if response_flat is not None:
        merge_section(doc['responses'].setdefault(str(status), new_section()), response_flat)
    doc['samples'] = (doc['samples'] + [{
        'at': now, 'path': path, 'query': query or '', 'status': status,
        'request': _bounded(mask(request_json)) if request_kind == 'json' else None,
        'response': _bounded(mask(response_json)) if response_kind == 'json' else None}])[-MAX_SAMPLES:]
    for event in events:
        _register_drift(doc, event, now)
    return doc


# --------------------------------------------------------------------------- reading what it learnt

def baseline_of(doc: dict, now: str) -> dict:
    """The shape it has now, as what is known and accepted."""
    sections = {'request': doc['request'], **{f'response {status}': section for status, section in doc['responses'].items()}}
    return {'at': now, 'count': doc['count'], 'statuses': sorted(doc['statuses']),
            'signature': {where: signature(section) for where, section in sections.items()},
            'required': {where: required_paths(section) for where, section in sections.items()}}


def with_baseline(doc: dict, now: str) -> dict:
    """Frozen: the changes pending are accepted (only how many is kept)."""
    accepted = {'at': now, 'accepted_changes': len(doc.get('drift') or [])}
    return {**doc, 'baseline': baseline_of(doc, now), 'drift': [],
            'baseline_history': [*(doc.get('baseline_history') or []), accepted]}


def state_of(doc: dict) -> str:
    if not doc.get('baseline'):
        return 'sin línea base'
    return f'{len(doc["drift"])} cambio(s)' if doc['drift'] else 'sin cambios'


def _child_key(path: str, parent: str) -> str | None:
    rest = path[len(parent):]
    if rest.startswith('.'):
        return rest[1:]
    return rest[2:-2] if rest.startswith("['") else None


def observed_schema(section: dict) -> dict:
    """JSON Schema of the observed shape (required: present every time, with 2+ observations)."""
    fields = section['fields']
    if '$' not in fields:
        return {}
    children: dict[str, list[str]] = {}
    for path in fields:
        parent = parent_path(path)
        if parent is not None:
            children.setdefault(parent, []).append(path)
    enough = section['total'] >= 2

    def build(path):
        types = sorted(fields[path]['types'])
        if set(types) == {'integer', 'number'}:
            types = ['number']
        schema = {'type': types[0] if len(types) == 1 else types}
        props, required = {}, []
        for child in children.get(path, []):
            key = _child_key(child, path)
            if key is not None:
                props[key] = build(child)
                if enough and fields[child]['count'] == fields[path]['count']:
                    required.append(key)
        if props:
            schema['properties'] = props
            if required:
                schema['required'] = sorted(required)
        if path + '[*]' in fields:
            schema['items'] = build(path + '[*]')
        return schema
    return build('$')


def field_rows(section: dict) -> list[dict]:
    """{path, types, count, base (how many times it could have come), required, examples}, by path."""
    fields, required = section['fields'], set(required_paths(section))
    rows = []
    for path in sorted(fields):
        parent = parent_path(path)
        rows.append({'path': path, 'types': sorted(fields[path]['types']), 'count': fields[path]['count'],
                     'base': fields[parent]['count'] if parent in fields else section['total'],
                     'required': path in required, 'examples': list(fields[path]['examples'])})
    return rows


def sections_of(doc: dict) -> list[dict]:
    """What it sends and answers, part by part, for a person: only the parts with JSON observed."""
    parts = [('Solicitud', doc['request'])] + [(f'Respuesta {status}', s) for status, s in sorted(doc['responses'].items())]
    return [{'label': label, 'total': section['total'], 'fields': field_rows(section), 'schema': observed_schema(section)}
            for label, section in parts if section['total']]


def placeholders(value):
    """A body to send again: each hidden value becomes a {{variable}} to fill in."""
    if isinstance(value, dict):
        return {k: '{{' + re.sub(r'\W+', '_', k) + '}}' if v == '***' else placeholders(v) for k, v in value.items()}
    if isinstance(value, list):
        return [placeholders(v) for v in value]
    return value
