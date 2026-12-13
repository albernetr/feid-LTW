"""`Mock` (WB-23): a small server on this machine that answers as a component's contract says, instead of forwarding
(that is a tap). Its port is unique in the installation, shared with the taps. What it answers with, and in which order
of preference, is `mock_response`."""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
import re

from feid_quality.shared_kernel.errors import InvalidValue

from .tap import MAX_PORT, MIN_PORT


@dataclasses.dataclass(frozen=True)
class Mock:
    id: str
    project_id: str
    name: str
    listen_port: int
    test_item_id: str            # the component whose contract it answers for
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    delay_ms: int = 0            # how long it takes to answer, unless a scenario step says otherwise
    rules: list = dataclasses.field(default_factory=list)   # the scenarios: see `checked_rules`

    def __post_init__(self) -> None:
        if not self.name:
            raise InvalidValue('El mock necesita un nombre')
        if not MIN_PORT <= self.listen_port <= MAX_PORT:
            raise InvalidValue(f'El puerto debe estar entre {MIN_PORT} y {MAX_PORT}')
        if not self.test_item_id:
            raise InvalidValue('El mock responde por el contrato de un componente: falta elegirlo')
        checked_delay(self.delay_ms)


# --------------------------------------------------------------------------- delays and scenarios
MAX_DELAY_MS, MAX_RULES, MAX_STEPS, MAX_STEP_BODY = 10_000, 50, 20, 100_000
REPEATS = ('last', 'cycle')
SOURCES, OPERATORS = ('query', 'header', 'body'), ('equals', 'contains', 'regex', 'exists', 'missing')
MAX_CONDITIONS, MAX_PATTERN = 10, 300
NEVER_SEEN = ('authorization', 'proxy-authorization', 'cookie', 'set-cookie')   # credentials never reach a mock, so no condition can look at them
METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS')


def checked_delay(value, what: str = 'El retardo') -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_DELAY_MS:
        raise InvalidValue(f'{what} va de 0 a {MAX_DELAY_MS} ms')
    return value


def _checked_step(step, where: str) -> dict:
    if not isinstance(step, dict):
        raise InvalidValue(f'{where}: cada paso es un objeto')
    status = step.get('status')
    if isinstance(status, bool) or not isinstance(status, int) or not 100 <= status <= 599:
        raise InvalidValue(f'{where}: el código HTTP va de 100 a 599')
    body = step.get('body')
    if body is not None and (not isinstance(body, str) or len(body) > MAX_STEP_BODY):
        raise InvalidValue(f'{where}: el cuerpo es un texto de hasta {MAX_STEP_BODY} caracteres')
    delay = step.get('delay_ms')
    return {'status': status, 'body': body, 'delay_ms': None if delay is None else checked_delay(delay, f'{where}: el retardo')}


def _checked_condition(condition, where: str) -> dict:
    if not isinstance(condition, dict):
        raise InvalidValue(f'{where}: cada condición es un objeto')
    source, operator = condition.get('source'), condition.get('op') or 'equals'
    name, value = str(condition.get('name') or '').strip(), condition.get('value')
    if source not in SOURCES or operator not in OPERATORS:
        raise InvalidValue(f'{where}: la condición mira {"/".join(SOURCES)} y compara con {", ".join(OPERATORS)}')
    if source == 'header' and name.lower() in NEVER_SEEN:
        raise InvalidValue(f'{where}: un mock no recibe {name}: las credenciales no llegan')
    if not name and not (source == 'body' and operator in ('contains', 'regex')):    # a body with no path is looked at as a whole text
        raise InvalidValue(f'{where}: falta el nombre ({"el campo $.a.b del cuerpo" if source == "body" else source})')
    if source == 'body' and name and not name.startswith('$'):
        raise InvalidValue(f'{where}: el campo del cuerpo se escribe como $.a.b[0]')
    if operator in ('exists', 'missing'):
        value = None
    else:
        value = '' if value is None else str(value)
        if len(value) > MAX_PATTERN:
            raise InvalidValue(f'{where}: el valor admite hasta {MAX_PATTERN} caracteres')
    if operator == 'regex':
        try:
            re.compile(value)
        except re.error as exc:
            raise InvalidValue(f'{where}: la expresión regular no es válida ({exc})') from exc
    return {'source': source, 'name': name, 'op': operator, 'value': value}


def checked_rules(rules) -> list[dict]:
    """The scenarios as they are kept. A scenario is, for one operation (method and route as the contract writes it),
    the steps it answers in order — «first a 503, then a 200» — staying on the last or starting over. A step with no
    body answers what the contract declares for its code."""
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise InvalidValue(f'Los escenarios son una lista de hasta {MAX_RULES}')
    found, unconditional = [], set()
    for number, rule in enumerate(rules, 1):
        where = f'Escenario {number}'
        if not isinstance(rule, dict):
            raise InvalidValue(f'{where}: debe ser un objeto')
        method, path = str(rule.get('method') or '').upper(), str(rule.get('path') or '').strip()
        if method not in METHODS or not path.startswith('/'):
            raise InvalidValue(f'{where}: falta el método o la ruta (empieza con «/»)')
        when = rule.get('when') or []
        if not isinstance(when, list) or len(when) > MAX_CONDITIONS:
            raise InvalidValue(f'{where}: las condiciones son una lista de hasta {MAX_CONDITIONS}')
        if not when:
            if (method, path) in unconditional:
                raise InvalidValue(f'{where}: {method} {path} ya tiene un escenario sin condiciones (no se alcanzaría)')
            unconditional.add((method, path))
        repeat = rule.get('repeat') or 'last'
        steps = rule.get('steps')
        if repeat not in REPEATS or not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
            raise InvalidValue(f'{where}: de 1 a {MAX_STEPS} pasos, y se repite «last» o «cycle»')
        found.append({'method': method, 'path': path, 'repeat': repeat,
                      'when': [_checked_condition(c, f'{where}, condición {i}') for i, c in enumerate(when, 1)],
                      'steps': [_checked_step(step, f'{where}, paso {i}') for i, step in enumerate(steps, 1)]})
    return found


def _json_at(document, path: str):
    """(found, value) of '$.a.b[0].c' in a parsed JSON document."""
    current = document
    for name, index in re.findall(r'\.([^.\[\]]+)|\[(\d+)\]', path[1:] if path.startswith('$') else path):
        try:
            current = current[name] if name else current[int(index)]
        except (KeyError, IndexError, TypeError):
            return False, None
    return True, current


def _text_of(value) -> str:
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else 'null' if value is None else \
        str(value).lower() if isinstance(value, bool) else str(value)


def condition_holds(condition: dict, query: dict, headers: dict, body: str) -> bool:
    """One condition against a request: its query (first value of each name), its headers (lowercase names) and body text."""
    source, name, operator, wanted = condition['source'], condition['name'], condition['op'], condition.get('value') or ''
    if source == 'query':
        found, value = name in query, query.get(name)
    elif source == 'header':
        found, value = name.lower() in headers, headers.get(name.lower())
    elif not name:
        found, value = bool(body), body
    else:
        try:
            found, value = _json_at(json.loads(body), name)
        except ValueError:
            found, value = False, None
    if operator in ('exists', 'missing'):
        return found if operator == 'exists' else not found
    if not found:
        return False
    text = _text_of(value)
    return text == wanted if operator == 'equals' else wanted in text if operator == 'contains' else bool(re.search(wanted, text))


def rule_for(rules, method: str, template: str, query: dict | None = None, headers: dict | None = None,
             body: str = '') -> tuple[int, dict] | None:
    """(its place in the list, the scenario) that answers this request: the first with conditions that all hold, in the
    order they were written, and failing that the one with none."""
    mine = [(i, r) for i, r in enumerate(rules or []) if r['method'] == method.upper() and r['path'] == template]
    for i, rule in mine:
        if rule.get('when') and all(condition_holds(c, query or {}, headers or {}, body) for c in rule['when']):
            return i, rule
    return next(((i, r) for i, r in mine if not r.get('when')), None)


def step_for(rule: dict, calls_before: int) -> dict:
    """Which step answers the call that comes after `calls_before` others."""
    steps = rule['steps']
    return steps[calls_before % len(steps) if rule.get('repeat') == 'cycle' else min(calls_before, len(steps) - 1)]


def step_answer_body(body: str | None) -> tuple[str, str]:
    """(content type, body) of a step that wrote its own body."""
    try:
        json.loads(body or '')
        return 'application/json', body or ''
    except ValueError:
        return 'text/plain', body or ''
