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


GOOD = {
    'status': {'expected': 200}, 'status_in': {'expected': [200, 201]}, 'json_equals': {'path': '$.name', 'expected': 'Ana'},
    'json_exists': {'path': '$.nested.ok'}, 'json_not_exists': {'path': '$.nada'}, 'json_type': {'path': '$.id', 'expected': 'integer'},
    'json_regex': {'path': '$.name', 'expected': '^A'}, 'contains': {'expected': 'Ana'}, 'not_contains': {'expected': 'Beto'},
    'header_equals': {'name': 'content-type', 'expected': 'application/json'}, 'json_schema': {'schema': {'type': 'object'}},
}


@pytest.mark.parametrize('kind', sorted(set(GOOD) & set(ASSERTION_TYPES)))
def test_a_rule_passes_when_it_holds_and_fails_when_it_does_not(kind):
    [held] = check_assertions(response(), [{'type': kind, **GOOD[kind]}])
    assert held['passed'], held
    [failed] = check_assertions(response('esto no es JSON: Beto', 500, **{'Content-Type': 'text/plain'}), [{'type': kind, **GOOD[kind]}])
    assert kind in ('json_not_exists',) or not failed['passed'], failed


def test_every_type_of_the_vocabulary_is_evaluated():
    for kind, spec in ASSERTION_TYPES.items():
        rule = {'type': kind, 'path': '$.id', 'name': 'x', 'expected': 1}
        [found] = check_assertions(response(), [rule])
        assert 'passed' in found and 'desconocid' not in str(found).lower(), kind


def test_values_are_taken_from_the_body_and_the_headers():
    found = run_extractions(response(**{'X-Id': '9'}), [{'name': 'a', 'source': 'json', 'path': '$.tags[1]'},
                                                        {'name': 'b', 'source': 'header', 'path': 'X-Id'}])
    assert found == ({'a': 'b', 'b': '9'}, [])
