"""The bench's rules as the tests another client runs (WB-11): JavaScript with chai, the same in Postman (pm.test)
and Bruno (test/expect), each with its own way of reading the response. A rule that has no faithful translation
is reported, never approximated."""
from __future__ import annotations

import json
import re

POSTMAN = {'test': 'pm.test', 'expect': 'pm.expect', 'status': 'pm.response.code', 'json': 'pm.response.json()',
           'text': 'pm.response.text()', 'header': 'pm.response.headers.get({})', 'time': 'pm.response.responseTime'}
BRUNO = {'test': 'test', 'expect': 'expect', 'status': 'res.getStatus()', 'json': 'res.getBody()',
         'text': "(typeof res.getBody() === 'string' ? res.getBody() : JSON.stringify(res.getBody()))",
         'header': 'res.getHeader({})', 'time': 'res.getResponseTime()'}
_SEGMENT = re.compile(r"\.([A-Za-z_$][\w$]*)|\[(\d+)\]|\[['\"]([^'\"]+)['\"]\]|\.([^.\[\]]+)")
_TYPES = {'string': "a('string')", 'number': "a('number')", 'boolean': "a('boolean')", 'array': "an('array')",
          'object': "an('object')", 'null': 'null', 'integer': 'satisfy(Number.isInteger)'}


def accessor(path: str, root: str) -> str | None:
    """`$.a.b[0]['c-d']` -> `root.a.b[0]["c-d"]`; None for what JavaScript cannot read directly (wildcards,
    filters, recursion)."""
    path = (path or '').strip()
    if not path.startswith('$') or any(t in path for t in ('*', '?', '..', '(')):
        return None
    rest, out, position = path[1:], root, 0
    for match in _SEGMENT.finditer(rest):
        if match.start() != position:
            return None
        name, index, quoted, loose = match.groups()
        key = name or quoted or loose
        out += f'[{index}]' if index is not None else (f'.{key}' if name else f'[{json.dumps(key)}]')
        position = match.end()
    return out if position == len(rest) else None


def _value(expected):
    """What the rule expects, as JavaScript: a number or a boolean as such, JSON as it is written, else a text."""
    if isinstance(expected, str):
        try:
            return json.dumps(json.loads(expected), ensure_ascii=False)
        except ValueError:
            return json.dumps(expected, ensure_ascii=False)
    return json.dumps(expected, ensure_ascii=False)


def test_of(rule: dict, api: dict) -> str | None:
    kind, expected = rule.get('type'), rule.get('expected')
    expect, test = api['expect'], api['test']
    path = rule.get('path') or ''
    target = accessor(path, api['json']) if path else None
    header = api['header'].format(json.dumps(rule.get('name') or ''))
    checks = {
        'status': lambda: f'{expect}({api["status"]}).to.eql({_value(expected)});',
        'status_in': lambda: f'{expect}({json.dumps([int(x) for x in str(expected).replace(" ", "").split(",") if x])})'
                             f'.to.include({api["status"]});',
        'response_time_max': lambda: f'{expect}({api["time"]}).to.be.at.most({_value(expected)});',
        'header_exists': lambda: f'{expect}({header}).to.exist;',
        'header_equals': lambda: f'{expect}({header}).to.eql({json.dumps(str(expected))});',
        'header_contains': lambda: f'{expect}({header}).to.include({json.dumps(str(expected))});',
        'contains': lambda: f'{expect}({api["text"]}).to.include({json.dumps(str(expected))});',
        'not_contains': lambda: f'{expect}({api["text"]}).to.not.include({json.dumps(str(expected))});',
        'body_equals': lambda: f'{expect}({api["text"]}).to.eql({json.dumps(str(expected))});',
        'regex': lambda: f'{expect}({api["text"]}).to.match(new RegExp({json.dumps(str(expected))}));',
        'non_empty': lambda: f'{expect}({api["text"]}).to.not.be.empty;',
        'empty': lambda: f'{expect}({api["text"]}).to.be.empty;',
    }
    if target:
        checks.update({
            'json_exists': lambda: f'{expect}({target}).to.not.be.undefined;',
            'json_not_exists': lambda: f'{expect}({target}).to.be.undefined;',
            'json_equals': lambda: f'{expect}({target}).to.eql({_value(expected)});',
            'json_not_equals': lambda: f'{expect}({target}).to.not.eql({_value(expected)});',
            'json_length': lambda: f'{expect}({target}).to.have.lengthOf({_value(expected)});',
            'json_contains': lambda: f'{expect}({target}).to.include({_value(expected)});',
            'json_regex': lambda: f'{expect}(String({target})).to.match(new RegExp({json.dumps(str(expected))}));',
            'numeric_greater': lambda: f'{expect}({target}).to.be.above({_value(expected)});',
            'numeric_greater_equal': lambda: f'{expect}({target}).to.be.at.least({_value(expected)});',
            'numeric_less': lambda: f'{expect}({target}).to.be.below({_value(expected)});',
            'numeric_less_equal': lambda: f'{expect}({target}).to.be.at.most({_value(expected)});',
        })
        if expected in _TYPES:
            checks['json_type'] = lambda: f'{expect}({target}).to.be.{_TYPES[expected]};'
    make = checks.get(kind)
    if make is None:
        return None
    try:
        body = make()
    except (TypeError, ValueError):
        return None
    label = ' '.join(str(rule[k]) for k in ('path', 'name', 'expected') if rule.get(k) not in (None, ''))
    return f'{test}({json.dumps(f"{kind} {label}".strip(), ensure_ascii=False)}, function () {{\n  {body}\n}});'


def tests(rules: list, api: dict) -> tuple[list[str], list[str]]:
    """(the tests, the rules left out)."""
    written, left = [], []
    for rule in rules or []:
        found = test_of(rule, api) if isinstance(rule, dict) else None
        if found:
            written.append(found)
        else:
            left.append(str((rule or {}).get('type') if isinstance(rule, dict) else rule))
    return written, left
