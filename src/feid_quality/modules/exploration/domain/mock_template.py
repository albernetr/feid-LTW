"""Templates in what a mock answers (WB-23): a scenario step's body may take values from the request that came in —
`{{query.tenant}}`, `{{header.x-role}}`, `{{path.dataset_id}}`, `{{body.user.name}}`, `{{body}}` — or make one up:
`{{uuid}}`, `{{now}}`, `{{timestamp}}`. `{{query.tenant|anónimo}}` says what to put when the request has none.

A placeholder may also call functions, nested as deep as needed: `{{upper(query.name)}}`,
`{{concat('Hola ', upper(query.name|anónimo))}}`, `{{add(body.qty, 1)}}`, `{{date(now(86400), '%d/%m/%Y')}}`. Only the
functions of `FUNCTIONS` exist — there is no evaluation of code, just this closed table — and a placeholder is parsed
when the scenario is saved, so a misspelt one is refused instead of being left as it is. A body that looks like JSON
gets the values escaped as strings, so a quote in the request cannot break the answer. Pure."""
from __future__ import annotations

import base64
import datetime as dt
import json
import random
import re
import uuid
from typing import Any, Callable

from feid_quality.shared_kernel.errors import InvalidValue

PLACEHOLDER = re.compile(r'\{\{\s*(.*?)\s*\}\}', re.S)
GENERATORS = ('uuid', 'now', 'timestamp')
SOURCES = ('query', 'header', 'path', 'body')
MAX_RENDERED = 1_000_000
MAX_DEPTH = 8
_TOKEN = re.compile(r'[A-Za-z0-9_.\-\[\]]+')
_NUMBER = re.compile(r'^-?\d+(?:\.\d+)?$')


class _Missing:
    """What a reference finds when the request does not have it (a JSON null is None, not this)."""

    def __repr__(self) -> str:
        return 'MISSING'


MISSING = _Missing()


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


# --------------------------------------------------------------------------- the functions

class _Env:
    def __init__(self, query: dict, headers: dict, body_text: str, path: dict, now: dt.datetime) -> None:
        self.query, self.headers, self.body_text, self.path, self.now = query, headers, body_text, path, now
        self.parsed_body: Any = MISSING

    def body(self):
        if self.parsed_body is MISSING:
            try:
                self.parsed_body = json.loads(self.body_text) if self.body_text else None
            except ValueError:
                self.parsed_body = None
        return self.parsed_body


def _text(value) -> str:
    return '' if value is MISSING or value is None else text_of(value)


def _number(value):
    try:
        number = float(_text(value))
    except ValueError:
        return None
    return int(number) if number == int(number) else number


def _arith(operation: Callable) -> Callable:
    def call(env, a, b):
        x, y = _number(a), _number(b)
        return '' if x is None or y is None else operation(x, y)
    return call


def _substr(env, value, start, length=None):
    text, begin = _text(value), _number(start)
    if begin is None:
        return ''
    count = _number(length) if length is not None else None
    return text[int(begin):] if count is None else text[int(begin):int(begin) + max(int(count), 0)]


def _random_int(env, low, high):
    a, b = _number(low), _number(high)
    return '' if a is None or b is None or a > b else random.randint(int(a), int(b))


def _now(env, offset=0):
    seconds = _number(offset) or 0
    return (env.now + dt.timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')


def _date(env, value, pattern='%Y-%m-%d'):
    text = _text(value)
    try:
        moment = dt.datetime.fromtimestamp(int(text), dt.timezone.utc) if text.isdigit() else \
            dt.datetime.fromisoformat(text.replace('Z', '+00:00'))
        return moment.strftime(_text(pattern))
    except (ValueError, OverflowError):
        return ''


def _default(env, value, fallback):
    return fallback if value is MISSING or value is None or _text(value) == '' else value


# name: (fewest arguments, most arguments or None, what it does with the environment and its arguments)
FUNCTIONS: dict[str, tuple[int, int | None, Callable]] = {
    'upper': (1, 1, lambda env, v: _text(v).upper()),
    'lower': (1, 1, lambda env, v: _text(v).lower()),
    'title': (1, 1, lambda env, v: _text(v).title()),
    'trim': (1, 1, lambda env, v: _text(v).strip()),
    'length': (1, 1, lambda env, v: len(_text(v))),
    'concat': (1, None, lambda env, *v: ''.join(_text(x) for x in v)),
    'replace': (3, 3, lambda env, v, old, new: _text(v).replace(_text(old), _text(new)) if _text(old) else _text(v)),
    'substr': (2, 3, _substr),
    'default': (2, 2, _default),
    'add': (2, 2, _arith(lambda a, b: a + b)),
    'sub': (2, 2, _arith(lambda a, b: a - b)),
    'mul': (2, 2, _arith(lambda a, b: a * b)),
    'random_int': (2, 2, _random_int),
    'pick': (1, None, lambda env, *v: random.choice([_text(x) for x in v])),
    'now': (0, 1, _now),
    'date': (1, 2, _date),
    'base64': (1, 1, lambda env, v: base64.b64encode(_text(v).encode('utf-8')).decode('ascii')),
}


# --------------------------------------------------------------------------- reading a placeholder

def _reference(token: str, expression: str) -> tuple:
    if token in GENERATORS:
        return ('ref', token, '')
    found = re.match(r'^(query|header|path|body)(.*)$', token, re.S)
    if not found:
        raise InvalidValue(f'«{{{{{expression}}}}}»: «{token}» no es una plantilla conocida (query.x, header.x, path.x, body.a.b, '
                           f'uuid, now, timestamp, o una función: {", ".join(sorted(FUNCTIONS))})')
    source, rest = found.groups()
    if source == 'body':
        if rest and not rest.startswith(('.', '[')):
            raise InvalidValue(f'«{{{{{expression}}}}}»: el campo del cuerpo se escribe body.a.b o body[0].a')
        return ('ref', 'body', rest)
    if not rest.startswith('.') or len(rest) < 2:
        raise InvalidValue(f'«{{{{{expression}}}}}»: falta el nombre ({source}.nombre)')
    return ('ref', source, rest[1:])


class _Reader:
    def __init__(self, expression: str) -> None:
        self.text, self.at, self.expression = expression, 0, expression

    def fail(self, why: str):
        raise InvalidValue(f'«{{{{{self.expression}}}}}»: {why}')

    def skip(self) -> None:
        while self.at < len(self.text) and self.text[self.at].isspace():
            self.at += 1

    def peek(self) -> str:
        self.skip()
        return self.text[self.at] if self.at < len(self.text) else ''

    def value(self, depth: int = 0) -> tuple:
        if depth > MAX_DEPTH:
            self.fail(f'las funciones se anidan hasta {MAX_DEPTH} niveles')
        mark = self.peek()
        if mark in ('"', "'"):
            return ('lit', self.quoted(mark))
        token = _TOKEN.match(self.text, self.at)
        if not token:
            self.fail('se esperaba un valor (una referencia, un texto entre comillas, un número o una función)')
        word = token.group(0)
        self.at = token.end()
        if self.peek() == '(':
            return self.call(word, depth)
        if _NUMBER.match(word):
            return ('lit', word)
        return _reference(word, self.expression)

    def quoted(self, quote: str) -> str:
        self.at += 1
        out = []
        while self.at < len(self.text):
            char = self.text[self.at]
            if char == '\\' and self.at + 1 < len(self.text):
                out.append(self.text[self.at + 1])
                self.at += 2
            elif char == quote:
                self.at += 1
                return ''.join(out)
            else:
                out.append(char)
                self.at += 1
        self.fail('falta cerrar unas comillas')

    def call(self, name: str, depth: int) -> tuple:
        if name not in FUNCTIONS:
            self.fail(f'«{name}» no es una función (hay: {", ".join(sorted(FUNCTIONS))})')
        self.at += 1                                    # the opening parenthesis
        args: list[tuple] = []
        if self.peek() == ')':
            self.at += 1
        else:
            while True:
                args.append(self.value(depth + 1))
                mark = self.peek()
                self.at += 1
                if mark == ')':
                    break
                if mark != ',':
                    self.fail(f'en {name}(…) se esperaba «,» o «)»')
        fewest, most, _ = FUNCTIONS[name]
        if len(args) < fewest or (most is not None and len(args) > most):
            self.fail(f'{name}() recibe ' + (f'{fewest}' if fewest == most else f'{fewest} o más' if most is None else f'de {fewest} a {most}') + ' valor(es)')
        return ('call', name, args)


def parse(expression: str) -> tuple[tuple, str | None]:
    """(what to compute, what to put when it is missing or None) for the inside of one placeholder."""
    reader = _Reader(expression)
    node = reader.value()
    reader.skip()
    if reader.at >= len(expression):
        return node, None
    if expression[reader.at] != '|':
        reader.fail(f'sobra «{expression[reader.at:]}»')
    return node, expression[reader.at + 1:]


def check(body: str) -> None:
    """Every placeholder of a body can be read: its functions exist, their arguments fit, its references are known."""
    for found in PLACEHOLDER.finditer(body or ''):
        parse(found.group(1))


# --------------------------------------------------------------------------- computing it

def _reference_value(env: _Env, source: str, what: str):
    if source == 'uuid':
        return str(uuid.uuid4())
    if source == 'now':
        return env.now.strftime('%Y-%m-%dT%H:%M:%SZ')
    if source == 'timestamp':
        return str(int(env.now.timestamp()))
    if source == 'query':
        return env.query.get(what, MISSING)
    if source == 'header':
        return env.headers.get(what.lower(), MISSING)
    if source == 'path':
        return env.path.get(what, MISSING)
    if not what:
        return env.body_text if env.body_text else MISSING
    found, value = json_at(env.body(), what)
    return value if found else MISSING


def _evaluate(node: tuple, env: _Env):
    kind = node[0]
    if kind == 'lit':
        return node[1]
    if kind == 'ref':
        return _reference_value(env, node[1], node[2])
    _, name, args = node
    return FUNCTIONS[name][2](env, *(_evaluate(arg, env) for arg in args))


def render(body: str, *, query: dict, headers: dict, body_text: str, path: dict, now: dt.datetime | None = None) -> str:
    """The body with every placeholder replaced; what the request lacks becomes its default, or nothing."""
    jsonish = (body or '').lstrip()[:1] in ('{', '[')
    env = _Env(query, headers, body_text, path, now or dt.datetime.now(dt.timezone.utc))

    def outside_a_string(at: int) -> bool:
        """A placeholder that is not inside the quotes of a JSON string (its value stands alone, as a number or a word)."""
        return PLACEHOLDER.sub('', body[:at]).replace('\\"', '').count('"') % 2 == 0

    def replace(match: re.Match) -> str:
        node, default = parse(match.group(1))
        value = _evaluate(node, env)
        text = (default or '') if value is MISSING else text_of(value)
        if text == '' and jsonish and outside_a_string(match.start()):
            return 'null'        # `{"n": {{add(query.n, 1)}}}` without its data stays JSON
        if isinstance(value, (dict, list)) or not jsonish:
            return text
        return json.dumps(text, ensure_ascii=False)[1:-1]
    return PLACEHOLDER.sub(replace, body or '')[:MAX_RENDERED]
