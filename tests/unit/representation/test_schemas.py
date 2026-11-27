"""E5.1: a versioned schema catalog; a version in use is never rewritten."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.bootstrap.runtime import build_runtime  # noqa: E402
from feid_quality.capabilities import CapabilityError, ErrorCode  # noqa: E402
from feid_quality.modules.governance.api import Actor, ActorKind  # noqa: E402
from feid_quality.platform.persistence.engine import memory_url  # noqa: E402

HUMAN = Actor('human-1', ActorKind.HUMAN, 'Tester')


@pytest.fixture
def rt():
    runtime = build_runtime(memory_url())
    runtime.pid = runtime.pipeline.invoke('projects.create', {'name': 'P'}, actor=HUMAN)['id']
    return runtime


def call(rt, capability, payload=None):
    return rt.pipeline.invoke(capability, payload, actor=HUMAN, project_id=rt.pid)


def test_builtins_are_seeded_read_only_and_cloneable(rt):
    keys = {s['key'] for s in call(rt, 'representation.schemas.list')['schemas']}
    assert {'requirement', 'user_story'} <= keys
    with pytest.raises(CapabilityError) as refused:
        call(rt, 'representation.schemas.update', {'key': 'user_story', 'name': 'Otra'})
    assert refused.value.code is ErrorCode.PRECONDITION_FAILED
    copy = call(rt, 'representation.schemas.clone', {'key': 'user_story', 'name': 'Historia del equipo'})
    assert (copy['cloned_from'], copy['version'], copy['is_builtin']) == ('user_story@1', 1, False)


def test_a_version_in_use_is_never_rewritten(rt):
    key = call(rt, 'representation.schemas.clone', {'key': 'requirement', 'name': 'R'})['key']
    fields = call(rt, 'representation.schemas.get', {'key': key})['field_schema']['fields']
    points = {'key': 'story_points', 'label': 'Story points', 'type': 'INTEGER'}
    first = call(rt, 'representation.schemas.update', {'key': key, 'fields': fields + [points]})
    assert (first['new_version'], first['field_schema']['version']) == (False, 1)   # nobody used it yet
    old = call(rt, 'requirements.create', {'title': 'A', 'schema_ref': key, 'attributes': {'story_points': 3}})
    second = call(rt, 'representation.schemas.update', {'key': key, 'fields': fields})
    assert (second['new_version'], second['removed'], second['records_on_previous']) == (True, ['story_points'], 1)
    kept = call(rt, 'requirements.update', {'requirement_id': old['id'], 'title': 'A2'})
    assert (kept['schema_version'], kept['attributes']['story_points']) == (1, 3)
    new = call(rt, 'requirements.create', {'title': 'B', 'schema_ref': key})
    assert new['schema_version'] == 2 and 'story_points' not in new['attributes']


def test_values_are_validated_by_their_declared_type(rt):
    key = call(rt, 'representation.schemas.create', {'artifact_type': 'REQUIREMENT', 'name': 'Tipado', 'fields': [
        {'key': 'points', 'label': 'Puntos', 'type': 'INTEGER', 'required': True},
        {'key': 'level', 'label': 'Nivel', 'allowed_values': ['alto', 'bajo']},
        {'key': 'rows', 'label': 'Tabla', 'type': 'ARRAY', 'item_type': 'DICTIONARY',
         'properties': [{'key': 'name', 'label': 'Nombre'}]}]})['key']
    ok = call(rt, 'requirements.create', {'title': 'x', 'schema_ref': key,
                                          'attributes': {'points': '4', 'rows': [{'name': ' a '}]}})
    assert ok['attributes'] == {'points': 4, 'level': '', 'rows': [{'name': 'a'}]}
    for bad, where in (({'points': 'cuatro'}, '$.points'), ({'points': 1, 'level': 'medio'}, '$.level'),
                       ({}, '$.points'), ({'points': 1, 'rows': [{'other': 1}]}, '$.rows[0]')):
        with pytest.raises(CapabilityError) as refused:
            call(rt, 'requirements.create', {'title': 'x', 'schema_ref': key, 'attributes': bad})
        assert refused.value.code is ErrorCode.VALIDATION_ERROR and where in refused.value.message
