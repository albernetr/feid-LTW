"""E4.2: requirements through the single door; the format lives in a schema, criteria have identity."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.bootstrap.runtime import build_runtime  # noqa: E402
from feid_quality.capabilities import CapabilityError, ErrorCode  # noqa: E402
from feid_quality.modules.governance.api import Actor, ActorKind, AutonomyLevel  # noqa: E402
from feid_quality.platform.persistence.engine import memory_url  # noqa: E402

HUMAN = Actor('human-1', ActorKind.HUMAN, 'Tester')


@pytest.fixture
def rt():
    runtime = build_runtime(memory_url())
    runtime.pid = runtime.pipeline.invoke('projects.create', {'name': 'P'}, actor=HUMAN)['id']
    return runtime


def call(rt, capability, payload=None, actor=HUMAN, **kwargs):
    return rt.pipeline.invoke(capability, payload, actor=actor, project_id=rt.pid, **kwargs)


def test_the_story_schema_has_no_planning_fields_and_refuses_unknown_ones(rt):
    story = call(rt, 'requirements.create', {'title': 'Login', 'attributes': {'as_a': 'usuario', 'risks': 'bloqueo'}})
    assert story['attributes']['as_a'] == 'usuario' and story['attributes']['risks'] == 'bloqueo'
    with pytest.raises(CapabilityError) as unknown:
        call(rt, 'requirements.create', {'title': 'x', 'attributes': {'story_points': 3}})   # not built in
    assert unknown.value.code is ErrorCode.VALIDATION_ERROR


def test_criteria_keep_identity_and_codes_across_edits(rt):
    call(rt, 'projects.codes.configure', {'artifact_type': 'ACCEPTANCE_CRITERION', 'prefix': 'CA'})
    first = call(rt, 'requirements.create', {'title': 'R', 'criteria': [{'given': 'g', 'when': 'w', 'then': 't'},
                                                                       {'text': 'libre'}]})
    kept = first['criteria'][1]
    edited = call(rt, 'requirements.update', {'requirement_id': first['id'], 'criteria': [
        {'id': kept['id'], 'text': 'libre'}, {'text': 'nuevo'}]})
    assert [(c['id'], c['code']) for c in edited['criteria']][0] == (kept['id'], 'CA-002')
    assert edited['criteria'][1]['code'] == 'CA-003' and edited['version'] == 2
    assert [c['format'] for c in first['criteria']] == ['GHERKIN', 'FREE_TEXT']


def test_an_approved_requirement_only_changes_in_allowed_hands(rt):
    r = call(rt, 'requirements.create', {'title': 'R'})
    call(rt, 'requirements.approve', {'requirement_id': r['id']})
    proposer = Actor('agent-1', ActorKind.AGENT, 'Agente', autonomy_level=AutonomyLevel.ACT_WITH_APPROVAL)
    with pytest.raises(CapabilityError) as blocked:
        call(rt, 'requirements.update', {'requirement_id': r['id'], 'title': 'cambio'}, actor=proposer,
             idempotency_key='k')
    assert blocked.value.code is ErrorCode.APPROVAL_REQUIRED
    assert call(rt, 'requirements.update', {'requirement_id': r['id'], 'title': 'cambio'})['version'] == 3


def test_a_requirement_others_depend_on_cannot_be_deleted(rt):
    base = call(rt, 'requirements.create', {'title': 'Base'})
    call(rt, 'requirements.create', {'title': 'Depende', 'depends_on': [base['id'], 'no-existe']})
    with pytest.raises(CapabilityError) as refused:
        call(rt, 'requirements.delete', {'requirement_id': base['id']})
    assert refused.value.code is ErrorCode.PRECONDITION_FAILED


def test_deleting_a_project_needs_its_requirements_gone_or_explicitly_included(rt):
    call(rt, 'requirements.create', {'title': 'R'})
    with pytest.raises(CapabilityError) as refused:
        call(rt, 'projects.delete', {})
    assert refused.value.code is ErrorCode.PRECONDITION_FAILED
    assert call(rt, 'projects.delete', {'include_requirements': True})['name'] == 'P'


def test_the_history_lists_every_version_newest_first_with_what_changed(rt):
    r = call(rt, 'requirements.create', {'title': 'R'})
    call(rt, 'requirements.update', {'requirement_id': r['id'], 'title': 'R2'})
    call(rt, 'requirements.transition', {'requirement_id': r['id'], 'to': 'IN_REVIEW'})
    versions = call(rt, 'requirements.history', {'requirement_id': r['id']})['versions']
    assert [v['version'] for v in versions] == [3, 2, 1]
    assert versions[0]['change_summary'] == 'Estado: IN_REVIEW' and versions[0]['created_by'] == HUMAN.id


def test_criteria_copied_from_another_requirement_get_their_own_identity(rt):
    original = call(rt, 'requirements.create', {'title': 'A', 'criteria': [{'text': 'uno'}]})
    copied = call(rt, 'requirements.create', {'title': 'B', 'criteria': [{'id': original['criteria'][0]['id'], 'text': 'uno'}]})
    assert copied['criteria'][0]['id'] != original['criteria'][0]['id']
