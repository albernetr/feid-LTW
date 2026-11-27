"""Deterministic evaluation of an HTTP response: assertions and extraction rules. The rules themselves (their
catalog and validation) belong to `materialization`; here they are only applied to what came back.

`response` is anything with `status_code`, `headers` (case-insensitive `.get`), `text`, `json()` and
`elapsed_ms`, such as `HttpResponse`."""
from __future__ import annotations

import copy
import json
import re

from .json_paths import PathError, extract_path, json_diff, prune_schema_path, remove_path, tokens

__all__ = ['JSON_TYPES', 'check_assertions', 'run_extractions']

JSON_TYPES = ('string', 'number', 'integer', 'boolean', 'array', 'object', 'null')
_NAME = re.compile(r'[\w.-]+')


def check_assertions(response, assertions, duration_ms=None) -> list[dict]:
    """One {rule, passed, actual} per rule. A malformed rule fails its assertion, it never breaks the run."""
    results = []
    for rule in assertions or []:
        kind = rule.get('type')
        try:
            actual, passed = _evaluate(response, rule, kind, duration_ms)
        except PathError:
            actual, passed = 'missing', kind == 'json_not_exists'
        except json.JSONDecodeError:
            actual, passed = 'missing/invalid JSON', False
        except Exception as exc:
            actual, passed = f'invalid: {exc}', False
        results.append({'rule': rule, 'passed': passed, 'actual': actual})
    return results


def run_extractions(response, rules) -> tuple[dict, list[str]]:
    """Pulls named values out of a response for the steps that follow. Returns (values, errors)."""
    values, errors = {}, []
    for rule in rules or []:
        name = rule.get('name')
        source = rule.get('source', 'json')
        try:
            if not name or not _NAME.fullmatch(name):
                raise ValueError('nombre de variable inválido')
            if source == 'json':
                values[name] = extract_path(response.json(), rule.get('path', ''))
            elif source == 'header':
                header = response.headers.get(rule.get('path', ''))
                if header is None:
                    raise PathError(rule.get('path', ''))
                values[name] = header
            elif source == 'status':
                values[name] = response.status_code
            elif source == 'regex':
                match = re.search(rule.get('path', ''), response.text)
                if not match:
                    raise PathError(rule.get('path', ''))
                values[name] = match.group(1) if match.groups() else match.group(0)
            else:
                raise ValueError(f'origen no soportado: {source}')
        except (PathError, ValueError, re.error, TypeError) as exc:
            errors.append(f'{name or "?"}: no se pudo extraer ({exc})')
    return values, errors


def _type_ok(value, name):
    if name == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    expected = {'string': str, 'boolean': bool, 'array': list, 'object': dict, 'null': type(None)}[name]
    return isinstance(value, expected)


def _json_at(response, rule):
    return extract_path(response.json(), rule.get('path', ''))


_NUMERIC = {'numeric_greater': lambda a, b: a > b, 'numeric_greater_equal': lambda a, b: a >= b,
            'numeric_less': lambda a, b: a < b, 'numeric_less_equal': lambda a, b: a <= b}


def _evaluate(response, rule, kind, duration_ms):
    expected = rule.get('expected')
    text_expected = str(expected if expected is not None else '')
    if kind == 'status':
        return response.status_code, response.status_code == int(expected)
    if kind == 'status_in':
        options = [int(x) for x in (expected if isinstance(expected, list) else str(expected).split(','))]
        return response.status_code, response.status_code in options
    if kind == 'response_time_max':
        actual = duration_ms if duration_ms is not None else response.elapsed_ms
        return actual, actual <= float(expected)
    if kind == 'header_exists':
        actual = response.headers.get(rule.get('name', ''))
        return actual, actual is not None
    if kind == 'header_equals':
        actual = response.headers.get(rule.get('name', ''))
        return actual, actual == text_expected
    if kind == 'header_contains':
        actual = response.headers.get(rule.get('name', ''))
        return actual, actual is not None and str(expected) in actual
    if kind == 'json_equals':
        actual = _json_at(response, rule)
        return actual, actual == expected
    if kind == 'json_not_equals':
        actual = _json_at(response, rule)
        return actual, actual != expected
    if kind == 'json_exists':
        return _json_at(response, rule), True
    if kind == 'json_not_exists':
        try:
            _json_at(response, rule)
        except PathError:
            return 'missing', True
        return 'present', False
    if kind == 'json_type':
        actual = _json_at(response, rule)
        if expected not in JSON_TYPES:
            raise TypeError('tipo JSON inválido')
        return type(actual).__name__, _type_ok(actual, expected)
    if kind == 'json_length':
        actual = _json_at(response, rule)
        return len(actual), len(actual) == int(expected)
    if kind == 'json_regex':
        actual = _json_at(response, rule)
        return actual, re.search(str(expected), str(actual)) is not None
    if kind == 'json_contains':
        actual = _json_at(response, rule)
        return actual, (expected in actual if isinstance(actual, (list, dict)) else str(expected) in str(actual))
    if kind in _NUMERIC:
        actual = _json_at(response, rule)
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return 'missing/invalid number', False
        return actual, _NUMERIC[kind](actual, float(expected))
    if kind == 'json_schema':
        import jsonschema
        schema = rule.get('schema')
        if not isinstance(schema, dict):
            raise TypeError('schema debe ser un objeto')
        schema, body = copy.deepcopy(schema), response.json()
        for path in rule.get('ignore', []):
            remove_path(body, path)
            prune_schema_path(schema, tokens(path))
        jsonschema.Draft202012Validator.check_schema(schema)
        errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(body), key=lambda e: list(map(str, e.path)))
        if errors:
            return [f'{"/".join(map(str, e.path)) or "(raíz)"}: {e.message}' for e in errors[:5]], False
        return 'válido', True
    if kind == 'json_matches':
        actual_body, wanted = response.json(), copy.deepcopy(expected)
        for path in rule.get('ignore', []):
            remove_path(actual_body, path)
            remove_path(wanted, path)
        differences = json_diff(wanted, actual_body)
        return (differences or 'idéntico'), not differences
    if kind == 'body_equals':
        return response.text[:1000], response.text == text_expected
    if kind == 'contains':
        return response.text[:1000], text_expected in response.text
    if kind == 'not_contains':
        return response.text[:1000], text_expected not in response.text
    if kind == 'regex':
        return response.text[:1000], re.search(str(expected), response.text) is not None
    if kind == 'non_empty':
        return response.text, bool(response.text)
    if kind == 'empty':
        return response.text, not response.text
    return 'unsupported', False
