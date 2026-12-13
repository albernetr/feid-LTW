"""`Mock` (WB-23): a small server on this machine that answers as a component's contract says, instead of forwarding
(that is a tap). Its port is unique in the installation, shared with the taps. What it answers with, and in which order
of preference, is `mock_response`."""
from __future__ import annotations

import dataclasses
import datetime as dt
import json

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


def checked_rules(rules) -> list[dict]:
    """The scenarios as they are kept. A scenario is, for one operation (method and route as the contract writes it),
    the steps it answers in order — «first a 503, then a 200» — staying on the last or starting over. A step with no
    body answers what the contract declares for its code."""
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise InvalidValue(f'Los escenarios son una lista de hasta {MAX_RULES}')
    found, seen = [], set()
    for number, rule in enumerate(rules, 1):
        where = f'Escenario {number}'
        if not isinstance(rule, dict):
            raise InvalidValue(f'{where}: debe ser un objeto')
        method, path = str(rule.get('method') or '').upper(), str(rule.get('path') or '').strip()
        if method not in METHODS or not path.startswith('/'):
            raise InvalidValue(f'{where}: falta el método o la ruta (empieza con «/»)')
        if (method, path) in seen:
            raise InvalidValue(f'{where}: {method} {path} ya tiene un escenario')
        seen.add((method, path))
        repeat = rule.get('repeat') or 'last'
        steps = rule.get('steps')
        if repeat not in REPEATS or not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
            raise InvalidValue(f'{where}: de 1 a {MAX_STEPS} pasos, y se repite «last» o «cycle»')
        found.append({'method': method, 'path': path, 'repeat': repeat,
                      'steps': [_checked_step(step, f'{where}, paso {i}') for i, step in enumerate(steps, 1)]})
    return found


def rule_for(rules, method: str, template: str) -> dict | None:
    return next((r for r in rules or [] if r['method'] == method.upper() and r['path'] == template), None)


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
