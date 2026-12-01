"""`ltw.spec_bundle/1` (AGENTS.md): how an agent hands over or reads the planning document —requirements with their
acceptance criteria and the test cases that verify them—, whether or not something runs them yet."""
from __future__ import annotations

from feid_quality.shared_kernel.artifacts import Priority

FORMAT = 'ltw.spec_bundle/1'
PRIORITIES = [p.value.lower() for p in (Priority.LOW, Priority.MEDIUM, Priority.HIGH, Priority.CRITICAL)]
TEST_TYPES = ['functional', 'regression', 'smoke', 'exploratory']
TITLE = {'type': 'string', 'minLength': 1, 'maxLength': 200}
_TEXT = {'type': 'string'}


def _object(properties: dict, *required: str) -> dict:
    return {'type': 'object', 'required': list(required), 'additionalProperties': False, 'properties': properties}


_CRITERION = _object({'text': {'type': 'string', 'minLength': 1}, 'status': {'enum': ['pending', 'met']}}, 'text')
_STEP = _object({'action': _TEXT, 'expected': _TEXT})
_TEST_CASE = _object({'title': TITLE, 'code': _TEXT, 'preconditions': _TEXT, 'steps': {'type': 'array', 'items': _STEP},
                      'priority': {'enum': PRIORITIES}, 'type': {'enum': TEST_TYPES}}, 'title')
_STORY = _object({'title': TITLE, 'code': _TEXT, 'as_a': _TEXT, 'i_want': _TEXT, 'so_that': _TEXT,
                  'priority': {'enum': PRIORITIES}, 'criteria': {'type': 'array', 'items': _CRITERION},
                  'test_cases': {'type': 'array', 'items': _TEST_CASE}}, 'title')
SCHEMA = {'$schema': 'https://json-schema.org/draft/2020-12/schema',
          '$id': 'https://local-test-workspace/ltw.spec_bundle.1.schema.json', 'title': FORMAT,
          **_object({'format': {'const': FORMAT}, 'project': _TEXT, 'stories': {'type': 'array', 'items': _STORY}},
                    'format', 'stories')}


def _path(error) -> str:
    return '$' + ''.join(f'[{p}]' if isinstance(p, int) else f'.{p}' for p in error.absolute_path)


def problems(bundle) -> list[dict]:
    """[{path, message}]: what to fix, path by path."""
    import jsonschema
    found = sorted(jsonschema.Draft202012Validator(SCHEMA).iter_errors(bundle), key=lambda e: list(map(str, e.absolute_path)))
    return [{'path': _path(e), 'message': e.message[:300]} for e in found]
