"""`Assertion` and `ExtractionRule` value objects and the `AssertionType` catalog (domain-model.md section 3.2):
the deterministic checks of a request and the values it hands to later steps. Rules keep the plain-dict shape
`ltw.spec/1` exposes, so a rule written by a person, the agent or an import is the same thing.

Evaluating a rule against a response is execution, not materialization: it stays with the engine (E6.3)."""
from __future__ import annotations

import re

from feid_quality.shared_kernel.errors import InvalidValue

ASSERTION_TYPES = {
    'status': {'label': 'Código HTTP igual a', 'fields': ['expected']},
    'status_in': {'label': 'Código HTTP en lista (200,201)', 'fields': ['expected']},
    'response_time_max': {'label': 'Tiempo máximo (ms)', 'fields': ['expected']},
    'header_exists': {'label': 'Header existe', 'fields': ['name']},
    'header_equals': {'label': 'Header igual a', 'fields': ['name', 'expected']},
    'header_contains': {'label': 'Header contiene', 'fields': ['name', 'expected']},
    'json_exists': {'label': 'JSONPath existe', 'fields': ['path']},
    'json_not_exists': {'label': 'JSONPath no existe', 'fields': ['path']},
    'json_equals': {'label': 'JSONPath igual a', 'fields': ['path', 'expected']},
    'json_not_equals': {'label': 'JSONPath distinto de', 'fields': ['path', 'expected']},
    'json_type': {'label': 'JSONPath es de tipo', 'fields': ['path', 'expected']},
    'json_length': {'label': 'JSONPath longitud igual a', 'fields': ['path', 'expected']},
    'json_regex': {'label': 'JSONPath cumple regex', 'fields': ['path', 'expected']},
    'json_contains': {'label': 'JSONPath contiene', 'fields': ['path', 'expected']},
    'numeric_greater': {'label': 'JSONPath mayor que', 'fields': ['path', 'expected']},
    'numeric_greater_equal': {'label': 'JSONPath mayor o igual que', 'fields': ['path', 'expected']},
    'numeric_less': {'label': 'JSONPath menor que', 'fields': ['path', 'expected']},
    'numeric_less_equal': {'label': 'JSONPath menor o igual que', 'fields': ['path', 'expected']},
    'json_schema': {'label': 'Cuerpo cumple JSON Schema', 'fields': ['schema']},
    'json_matches': {'label': 'Cuerpo JSON idéntico al esperado (ignorando campos)', 'fields': ['expected']},
    'body_equals': {'label': 'Cuerpo idéntico al texto esperado', 'fields': ['expected']},
    'contains': {'label': 'Cuerpo contiene texto', 'fields': ['expected']},
    'not_contains': {'label': 'Cuerpo no contiene texto', 'fields': ['expected']},
    'regex': {'label': 'Cuerpo cumple regex', 'fields': ['expected']},
    'non_empty': {'label': 'Cuerpo no vacío', 'fields': []},
    'empty': {'label': 'Cuerpo vacío', 'fields': []},
}
JSON_TYPES = ('string', 'number', 'integer', 'boolean', 'array', 'object', 'null')
EXTRACTION_SOURCES = ('json', 'header', 'status', 'regex')
_NUMERIC = ('status', 'response_time_max', 'json_length', 'numeric_greater', 'numeric_greater_equal', 'numeric_less',
            'numeric_less_equal')
_VARIABLE_NAME = re.compile(r'[\w.-]+')


def _json_path(path) -> bool:
    return isinstance(path, str) and path.strip().startswith('$')


def assertion_problem(rule) -> str | None:
    """What is wrong with an assertion rule, in words for a person, or None."""
    if not isinstance(rule, dict):
        return 'La aserción debe ser un objeto'
    kind = rule.get('type')
    spec = ASSERTION_TYPES.get(kind)
    if spec is None:
        return f'Tipo de aserción no soportado: {kind}'
    for field in spec['fields']:
        if rule.get(field) in (None, ''):
            return f'Falta el campo «{field}» en {kind}'
    if 'path' in spec['fields'] and not _json_path(rule['path']):
        return f'La ruta de {kind} es JSONPath y empieza con $ (p. ej. $.items[0].id): «{rule["path"]}»'
    if kind == 'json_schema' and not isinstance(rule.get('schema'), dict):
        return 'json_schema requiere un schema (objeto)'
    if kind == 'json_type' and rule.get('expected') not in JSON_TYPES:
        return 'Tipo JSON inválido'
    if kind in ('json_matches', 'json_schema') and (not isinstance(rule.get('ignore', []), list)
                                                    or not all(isinstance(x, str) for x in rule.get('ignore', []))):
        return '«ignore» debe ser una lista de rutas JSONPath'
    if kind in ('regex', 'json_regex'):
        try:
            re.compile(str(rule.get('expected', '')))
        except re.error as exc:
            return f'Expresión regular inválida: {exc}'
    if kind in _NUMERIC:
        try:
            float(rule['expected'])
        except (TypeError, ValueError):
            return 'El valor esperado debe ser numérico'
    return None


def extraction_problem(rule) -> str | None:
    if not isinstance(rule, dict):
        return 'La extracción debe ser un objeto'
    name = str(rule.get('name') or '')
    if not _VARIABLE_NAME.fullmatch(name):
        return f'Nombre de variable inválido en una extracción: «{name}»'
    source = rule.get('source', 'json')
    if source not in EXTRACTION_SOURCES:
        return f'Origen de extracción no soportado: {source}'
    if source in ('header', 'regex') and not str(rule.get('path') or '').strip():
        return f'La extracción «{name}» necesita una ruta'
    if source == 'json' and not _json_path(rule.get('path')):
        return f'La extracción «{name}» toma una ruta JSONPath que empieza con $ (p. ej. $.token)'
    return None


def clean_assertions(value, where: str = 'assertions') -> list[dict]:
    if value in (None, ''):
        return []
    if not isinstance(value, list):
        raise InvalidValue(f'{where}: se esperaba una lista de aserciones')
    for index, rule in enumerate(value, start=1):
        problem = assertion_problem(rule)
        if problem:
            raise InvalidValue(f'Aserción {index}: {problem}')
    return [dict(r) for r in value]


def clean_extractions(value, where: str = 'extract') -> list[dict]:
    if value in (None, ''):
        return []
    if not isinstance(value, list):
        raise InvalidValue(f'{where}: se esperaba una lista de extracciones')
    for rule in value:
        problem = extraction_problem(rule)
        if problem:
            raise InvalidValue(problem)
    return [dict(r) for r in value]
