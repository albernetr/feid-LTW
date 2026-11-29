"""Helpers for writing a test from a real response (CR-3), moved from the v1 `core` as they were: the JSON paths of a
response, which ones look volatile, its inferred schema, assertions that freeze a response, and a sample request
for a contract operation."""
from __future__ import annotations

import copy
import ipaddress
import json
import re
from urllib.parse import urljoin, urlparse, urlunparse

from feid_quality.modules.execution import api as _execution

remove_path = _execution.remove_path


_VOLATILE_KEY = re.compile(r'created|updated|modified|timestamp|expires|date|time|nonce|trace|request_?id|session|token|uuid|etag', re.I)


_VOLATILE_VALUE = re.compile(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}|^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)


MAX_SUGGESTED_PATHS = 500


def _path_segment(key):
    return f'.{key}' if re.fullmatch(r'[A-Za-z_][\w-]*', key) else f"['{key}']"


def suggest_volatile_paths(data):
    """Paths whose values usually change between calls (dates, uuids, tokens, epoch times): candidates to ignore."""
    found = set()

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, path + _path_segment(str(key)))
        elif isinstance(node, list):
            if node:
                walk(node[0], path + '[*]')
        else:
            key = re.split(r'[.\[\]\']+', path.rstrip(']'))[-1] if path else ''
            if isinstance(node, str) and _VOLATILE_VALUE.search(node):
                found.add(path)
            elif isinstance(node, (int, float)) and not isinstance(node, bool) and (node >= 10 ** 12 or (_VOLATILE_KEY.search(key) and node >= 10 ** 9)):
                found.add(path)
            elif isinstance(node, str) and _VOLATILE_KEY.search(key) and re.search(r'token|nonce|session|etag|trace', key, re.I):
                found.add(path)
    walk(data, '$')
    return sorted(found)


def json_paths(data, limit=MAX_SUGGESTED_PATHS):
    """Every JSONPath reachable in a sample value, with a short preview of what's there — so a path can be picked
    from what a response (or request) actually contains instead of typed from memory. Document order; `$` itself
    is left out since assertions always target something inside it."""
    found = []

    def preview(value):
        if isinstance(value, str):
            text = json.dumps(value, ensure_ascii=False)
            return text if len(text) <= 60 else text[:57] + '…"'
        if isinstance(value, bool) or value is None:
            return json.dumps(value)
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, list):
            return f'[{len(value)} elemento{"s" if len(value) != 1 else ""}]'
        return f'{{{len(value)} campo{"s" if len(value) != 1 else ""}}}'

    def walk(node, path):
        if len(found) >= limit:
            return
        if path != '$':
            found.append((path, preview(node)))
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, path + _path_segment(str(key)))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f'{path}[{index}]')
    walk(data, '$')
    return found


def infer_schema(value):
    """Small JSON Schema describing the structure (types, required keys, first array item)."""
    if isinstance(value, bool):
        return {'type': 'boolean'}
    if isinstance(value, int):
        return {'type': 'integer'}
    if isinstance(value, float):
        return {'type': 'number'}
    if isinstance(value, str):
        return {'type': 'string'}
    if value is None:
        return {'type': 'null'}
    if isinstance(value, list):
        schema = {'type': 'array'}
        if value:
            schema['items'] = infer_schema(value[0])
        return schema
    return {'type': 'object', 'required': sorted(value), 'properties': {k: infer_schema(v) for k, v in value.items()}}


def sample_value_for_schema(schema):
    """Un valor plausible para un fragmento de JSON Schema: prioriza 'example'/'default'/'enum' si el contrato
    los declara, si no cae a un placeholder según el tipo. No adivina el significado de negocio — solo deja
    la petición lista para completar en vez de vacía."""
    if not isinstance(schema, dict):
        return ''
    if 'example' in schema:
        return schema['example']
    if 'default' in schema:
        return schema['default']
    if schema.get('enum'):
        return schema['enum'][0]
    kind = schema.get('type')
    if kind in ('integer', 'number'):
        return 0
    if kind == 'boolean':
        return False
    if kind == 'array':
        item = sample_value_for_schema(schema.get('items') or {})
        return [item] if item not in ('', None) else []
    if kind == 'object' or schema.get('properties'):
        return {k: sample_value_for_schema(v) for k, v in (schema.get('properties') or {}).items()}
    return ''


def sample_request_for_operation(operation):
    """Query params (con sus nombres, listos para completar) y un body de ejemplo armados desde lo que el
    contrato OpenAPI declara para esta operación — para que «Probar» no abra una petición vacía que el propio
    endpoint va a rechazar por faltarle lo mínimo que exige."""
    query = {}
    for param in operation.get('parameters') or []:
        if param.get('in') == 'query':
            query[param['name']] = sample_value_for_schema(param.get('schema') or {})
    body = None
    content = (operation.get('requestBody') or {}).get('content') or {}
    json_schema = (content.get('application/json') or {}).get('schema')
    if json_schema:
        body = sample_value_for_schema(json_schema)
    return {'query': query, 'body': body}


def snapshot_assertions(status, body_text, mode='exact', ignore=()):
    """Turns an observed response into deterministic assertions.

    mode: 'status' (only the HTTP code), 'structure' (code + inferred JSON Schema), 'exact' (code + identical body).
    """
    if mode not in ('status', 'structure', 'exact'):
        raise ValueError('Modo de respuesta esperada inválido')
    rules = [{'type': 'status', 'expected': int(status)}]
    if mode == 'status':
        return rules
    try:
        parsed = json.loads(body_text)
    except (TypeError, ValueError):
        parsed = None
        is_json = False
    else:
        is_json = True
    if mode == 'structure':
        if not is_json:
            raise ValueError('La respuesta no es JSON: usa «exacta» o «solo código»')
        rules.append({'type': 'json_schema', 'schema': infer_schema(parsed)})
    elif is_json:
        wanted = copy.deepcopy(parsed)
        paths = [p for p in ignore if p]
        for path in paths:
            remove_path(wanted, path)
        rules.append({'type': 'json_matches', 'expected': wanted, 'ignore': paths})
    else:
        rules.append({'type': 'body_equals', 'expected': body_text})
    return rules
