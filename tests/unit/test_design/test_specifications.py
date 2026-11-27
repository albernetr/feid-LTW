"""E6.1: test specifications through the single door; steps have identity; what a specification verifies is a
trace link to a requirement and some of its criteria."""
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


def test_steps_keep_their_identity_and_copied_ones_get_their_own(rt):
    first = call(rt, 'test_design.specifications.create', {'title': 'A', 'steps': [{'action': 'uno'}, {'action': 'dos'}]})
    kept = first['steps'][1]['id']
    edited = call(rt, 'test_design.specifications.update', {'specification_id': first['id'], 'steps': [
        {'id': kept, 'action': 'dos'}, {'action': 'tres'}]})
    assert edited['steps'][0]['id'] == kept and edited['version'] == 2
    copy = call(rt, 'test_design.specifications.create', {'title': 'B', 'steps': [{'id': kept, 'action': 'dos'}]})
    assert copy['steps'][0]['id'] != kept


def test_it_verifies_a_requirement_and_only_that_requirements_criteria(rt):
    requirement = call(rt, 'requirements.create', {'title': 'R', 'criteria': [{'text': 'a'}]})
    other = call(rt, 'requirements.create', {'title': 'O', 'criteria': [{'text': 'b'}]})
    spec = call(rt, 'test_design.specifications.create', {'title': 'S', 'verifies': {
        'requirement_id': requirement['id'], 'criterion_ids': [requirement['criteria'][0]['id'], other['criteria'][0]['id']]}})
    assert spec['requirement_id'] == requirement['id'] and spec['criterion_ids'] == [requirement['criteria'][0]['id']]
    listed = call(rt, 'test_design.specifications.list', {'requirement_id': requirement['id']})['specifications']
    assert [s['id'] for s in listed] == [spec['id']]
    with pytest.raises(CapabilityError) as blocked:   # a verified requirement cannot be deleted
        call(rt, 'requirements.delete', {'requirement_id': requirement['id']})
    assert blocked.value.code is ErrorCode.PRECONDITION_FAILED


def test_an_approved_specification_only_changes_in_allowed_hands_and_keeps_its_history(rt):
    spec = call(rt, 'test_design.specifications.create', {'title': 'S'})
    call(rt, 'test_design.specifications.approve', {'specification_id': spec['id']})
    proposer = Actor('agent-1', ActorKind.AGENT, 'Agente', autonomy_level=AutonomyLevel.ACT_WITH_APPROVAL)
    with pytest.raises(CapabilityError) as blocked:
        call(rt, 'test_design.specifications.update', {'specification_id': spec['id'], 'title': 'cambio'},
             actor=proposer, idempotency_key='k')
    assert blocked.value.code is ErrorCode.APPROVAL_REQUIRED
    call(rt, 'test_design.specifications.update', {'specification_id': spec['id'], 'title': 'cambio'})
    versions = call(rt, 'test_design.specifications.history', {'specification_id': spec['id']})['versions']
    assert [v['version'] for v in versions] == [3, 2, 1]


def test_a_project_with_specifications_is_only_deleted_explicitly(rt):
    call(rt, 'test_design.specifications.create', {'title': 'S'})
    with pytest.raises(CapabilityError):
        call(rt, 'projects.delete', {})
    call(rt, 'projects.delete', {'include_requirements': True})
