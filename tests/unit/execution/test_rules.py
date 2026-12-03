"""The rules of a request: every assertion type, what a value is extracted with and what becomes of the variables."""
import json

import pytest

from feid_quality.modules.execution.domain.evaluation import check_assertions, run_extractions
from feid_quality.modules.execution.domain.http import Headers, HttpResponse
from feid_quality.modules.materialization.api import ASSERTION_TYPES

BODY = {'id': 7, 'name': 'Ana', 'tags': ['a', 'b'], 'when': '2026-01-01', 'nested': {'ok': True, 'none': None}}


def response(body=BODY, status=200, **headers):
    text = body if isinstance(body, str) else json.dumps(body)
    return HttpResponse(status, Headers({'Content-Type': 'application/json', **headers}), text, 5.0)


# every type: a rule that holds on that response and one that does not
RULES = {
    'status': ({'expected': 200}, {'expected': 404}),
    'status_in': ({'expected': [200, 201]}, {'expected': '400,500'}),
    'response_time_max': ({'expected': 50}, {'expected': 1}),
    'header_exists': ({'name': 'x-trace'}, {'name': 'x-nada'}),
    'header_equals': ({'name': 'content-type', 'expected': 'application/json'}, {'name': 'content-type', 'expected': 'text/html'}),
    'header_contains': ({'name': 'x-trace', 'expected': 'abc'}, {'name': 'x-trace', 'expected': 'zzz'}),
    'json_exists': ({'path': '$.nested.ok'}, {'path': '$.nested.nada'}),
    'json_not_exists': ({'path': '$.nada'}, {'path': '$.id'}),
    'json_equals': ({'path': '$.name', 'expected': 'Ana'}, {'path': '$.name', 'expected': 'Beto'}),
    'json_not_equals': ({'path': '$.name', 'expected': 'Beto'}, {'path': '$.name', 'expected': 'Ana'}),
    'json_type': ({'path': '$.id', 'expected': 'integer'}, {'path': '$.id', 'expected': 'string'}),
    'json_length': ({'path': '$.tags', 'expected': 2}, {'path': '$.tags', 'expected': 3}),
    'json_regex': ({'path': '$.when', 'expected': r'^\d{4}-'}, {'path': '$.name', 'expected': '^B'}),
    'json_contains': ({'path': '$.tags', 'expected': 'b'}, {'path': '$.tags', 'expected': 'c'}),
    'numeric_greater': ({'path': '$.id', 'expected': 6}, {'path': '$.id', 'expected': 7}),
    'numeric_greater_equal': ({'path': '$.id', 'expected': 7}, {'path': '$.id', 'expected': 8}),
    'numeric_less': ({'path': '$.id', 'expected': 8}, {'path': '$.id', 'expected': 7}),
    'numeric_less_equal': ({'path': '$.id', 'expected': 7}, {'path': '$.id', 'expected': 6}),
    'json_schema': ({'schema': {'type': 'object', 'required': ['id'], 'properties': {'id': {'type': 'integer'}}}},
                    {'schema': {'type': 'object', 'required': ['email']}}),
    'json_matches': ({'expected': {**BODY, 'when': 'otro día'}, 'ignore': ['$.when']}, {'expected': {**BODY, 'name': 'Beto'}}),
    'body_equals': ({'expected': json.dumps(BODY)}, {'expected': '{}'}),
    'contains': ({'expected': 'Ana'}, {'expected': 'Beto'}),
    'not_contains': ({'expected': 'Beto'}, {'expected': 'Ana'}),
    'regex': ({'expected': r'"id":\s*7'}, {'expected': r'"id":\s*8'}),
    'non_empty': ({}, None),
    'empty': (None, {}),
}


def test_the_table_covers_the_whole_vocabulary():
    assert set(RULES) == set(ASSERTION_TYPES)


@pytest.mark.parametrize('kind', sorted(RULES))
def test_a_rule_passes_when_it_holds_and_fails_when_it_does_not(kind):
    holds, breaks = RULES[kind]
    ok = response(**{'X-Trace': 'abc-123'})
    if holds is not None:
        [held] = check_assertions(ok, [{'type': kind, **holds}], duration_ms=5.0)
        assert held['passed'], held
    if breaks is not None:
        [failed] = check_assertions(ok, [{'type': kind, **breaks}], duration_ms=5.0)
        assert not failed['passed'], failed
    if kind in ('empty', 'non_empty'):
        [blank] = check_assertions(response(''), [{'type': kind}])
        assert blank['passed'] == (kind == 'empty')


@pytest.mark.parametrize('rule', [{'type': 'numeric_greater', 'path': '$.nested.ok', 'expected': 0},     # a boolean is not a number
                                  {'type': 'json_type', 'path': '$.id', 'expected': 'entero'},           # an unknown type
                                  {'type': 'json_schema', 'schema': 'no es un objeto'},
                                  {'type': 'status', 'expected': 'doscientos'},
                                  {'type': 'json_equals', 'path': '$.name', 'expected': 'Ana', 'x': 1, '_body': 'texto'},
                                  {'type': 'inventado'}])
def test_a_malformed_rule_fails_its_assertion_and_never_breaks_the_run(rule):
    results = check_assertions(response(), [rule, {'type': 'status', 'expected': 200}])
    assert len(results) == 2 and results[1]['passed']
    assert not results[0]['passed'] or rule['type'] == 'json_equals'


def test_a_json_rule_on_a_body_that_is_not_json_fails_and_says_so():
    [found] = check_assertions(response('<html>error</html>', 500, **{'Content-Type': 'text/html'}),
                               [{'type': 'json_equals', 'path': '$.name', 'expected': 'Ana'}])
    assert not found['passed'] and 'json' in str(found['actual']).lower()


def test_what_a_schema_and_a_comparison_ignore_does_not_count():
    body = {**BODY, 'when': 12}
    [schema] = check_assertions(response(body), [{'type': 'json_schema', 'ignore': ['$.when'],
                                                  'schema': {'type': 'object', 'properties': {'when': {'type': 'string'}}}}])
    assert schema['passed'], schema
    [diff] = check_assertions(response(body), [{'type': 'json_matches', 'expected': BODY}])
    assert not diff['passed'] and 'when' in str(diff['actual'])


def test_values_are_taken_from_the_body_and_the_headers():
    found = run_extractions(response(**{'X-Id': '9'}), [{'name': 'a', 'source': 'json', 'path': '$.tags[1]'},
                                                        {'name': 'b', 'source': 'header', 'path': 'X-Id'}])
    assert found == ({'a': 'b', 'b': '9'}, [])
