"""E6.2a: a test specification's implementation — each technical step tied to the test step it carries out; it
IMPLEMENTS a version of the specification and shows when it fell behind."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.bootstrap.runtime import build_runtime  # noqa: E402
from feid_quality.capabilities import CapabilityError  # noqa: E402
from feid_quality.modules.governance.api import Actor, ActorKind  # noqa: E402
from feid_quality.platform.persistence.engine import memory_url  # noqa: E402

HUMAN = Actor('human-1', ActorKind.HUMAN, 'Tester')


@pytest.fixture
def rt():
    runtime = build_runtime(memory_url())
    runtime.pid = runtime.pipeline.invoke('projects.create', {'name': 'P'}, actor=HUMAN)['id']
    return runtime


def call(rt, capability, payload=None, actor=HUMAN, **kwargs):
    return rt.pipeline.invoke(capability, payload, actor=actor, project_id=rt.pid, **kwargs)


def _spec(rt):
    spec = call(rt, 'test_design.specifications.create', {'title': 'S', 'steps': [{'action': 'a'}, {'action': 'b'}]})
    return spec, [s['id'] for s in spec['steps']]


def save(rt, spec, steps, **extra):
    return call(rt, 'materialization.implementations.save_for_specification',
                {'specification_id': spec['id'], 'steps': steps, **extra})['implementation']


def test_steps_follow_the_specification_and_a_trial_proof_is_not_a_new_version(rt):
    spec, (a, b) = _spec(rt)
    first = save(rt, spec, [{'test_step_id': b, 'kind': 'HTTP', 'technical': {'method': 'POST', 'path': '/x'}},
                            {'test_step_id': a, 'kind': 'MANUAL'}, {'test_step_id': 'not-a-step', 'kind': 'HTTP'}])
    assert [s['test_step_id'] for s in first['steps']] == [b] and first['kind'] == 'HTTP' and first['automated']
    proven = dict(first['steps'][0]['technical'], last_run_status='passed')
    again = save(rt, spec, [{'test_step_id': b, 'kind': 'HTTP', 'technical': proven}])
    assert again['version'] == 1 and again['steps'][0]['technical']['last_run_status'] == 'passed'
    changed = save(rt, spec, [{'test_step_id': b, 'kind': 'HTTP', 'technical': {'method': 'GET', 'path': '/x'}}])
    assert changed['version'] == 2 and changed['steps'][0]['id'] == first['steps'][0]['id']


def test_it_shows_when_the_specification_moved_on(rt):
    spec, (a, _) = _spec(rt)
    save(rt, spec, [{'test_step_id': a, 'kind': 'UI', 'technical': {'action': 'click'}}])
    call(rt, 'test_design.specifications.update', {'specification_id': spec['id'], 'title': 'S2'})
    found = call(rt, 'materialization.implementations.for_specification', {'specification_id': spec['id']})
    assert found['outdated'] and found['implementation']['specification_version'] == 1
    with pytest.raises(CapabilityError):   # a browser step needs an action
        save(rt, spec, [{'test_step_id': a, 'kind': 'UI', 'technical': {}}])


def test_nothing_to_carry_out_means_no_implementation_and_it_goes_with_its_specification(rt):
    spec, (a, _) = _spec(rt)
    save(rt, spec, [{'test_step_id': a, 'kind': 'HTTP'}])
    assert save(rt, spec, [{'test_step_id': a, 'kind': 'MANUAL'}]) is None
    assert save(rt, spec, [], linked_case_id='v1-case')['linked_case_id'] == 'v1-case'   # a linked case is enough
    call(rt, 'test_design.specifications.delete', {'specification_id': spec['id']})
    assert call(rt, 'materialization.implementations.list')['implementations'] == []
