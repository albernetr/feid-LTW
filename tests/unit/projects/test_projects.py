"""E4.1: projects through the single door, with the rules the v1 already had."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.bootstrap.runtime import build_runtime  # noqa: E402
from feid_quality.capabilities import CapabilityError, ErrorCode  # noqa: E402
from feid_quality.modules.governance.api import Actor, ActorKind  # noqa: E402
from feid_quality.modules.projects import api as projects  # noqa: E402
from feid_quality.modules.traceability.api import artifact_history  # noqa: E402
from feid_quality.platform.persistence.engine import memory_url  # noqa: E402

HUMAN = Actor('human-1', ActorKind.HUMAN, 'Tester')


@pytest.fixture
def rt():
    return build_runtime(memory_url())


def call(rt, capability, payload=None, project_id=None):
    return rt.pipeline.invoke(capability, payload, actor=HUMAN, project_id=project_id)


def test_names_are_unique_ignoring_capitalization_and_required(rt):
    call(rt, 'projects.create', {'name': 'Pagos'})
    with pytest.raises(CapabilityError) as taken:
        call(rt, 'projects.create', {'name': ' pagos'})
    with pytest.raises(CapabilityError) as blank:
        call(rt, 'projects.create', {'name': '  '})
    assert taken.value.code is ErrorCode.CONFLICT and blank.value.code is ErrorCode.VALIDATION_ERROR


def test_a_prefix_is_locked_once_a_code_was_handed_out(rt):
    pid = call(rt, 'projects.create', {'name': 'P'})['id']
    assert call(rt, 'projects.codes.next', {'artifact_type': 'REQUIREMENT'}, pid)['codes'] == []   # uncoded
    first = call(rt, 'projects.codes.configure', {'artifact_type': 'REQUIREMENT', 'prefix': 'hu', 'reserve': 2}, pid)
    assert first['codes'] == ['HU-001', 'HU-002']
    assert call(rt, 'projects.codes.next', {'artifact_type': 'REQUIREMENT'}, pid)['codes'] == ['HU-003']
    with pytest.raises(CapabilityError) as locked:
        call(rt, 'projects.codes.configure', {'artifact_type': 'REQUIREMENT', 'prefix': 'RQ'}, pid)
    assert locked.value.code is ErrorCode.PRECONDITION_FAILED


def test_every_change_is_a_version_and_an_id_that_comes_back_continues_its_history(rt):
    pid = call(rt, 'projects.create', {'name': 'P'})['id']
    call(rt, 'projects.update', {'description': 'd'}, pid)
    call(rt, 'projects.update', {'description': 'd'}, pid)   # same content: no new version
    call(rt, 'projects.delete', {}, pid)
    again = call(rt, 'projects.create', {'name': 'P', 'id': pid})
    with rt.engine.connect() as connection:
        assert [v.version for v in artifact_history(connection, 'PROJECT', pid)] == [1, 2, 3]
    assert again['version'] == 3


def test_archiving_is_reversible_and_agents_cannot_archive(rt):
    pid = call(rt, 'projects.create', {'name': 'P'})['id']
    assert call(rt, 'projects.archive', {}, pid)['lifecycle_status'] == 'ARCHIVED'
    assert call(rt, 'projects.restore', {}, pid)['lifecycle_status'] == 'ACTIVE'
    agent = Actor('agent-1', ActorKind.AGENT, 'Agente')
    with pytest.raises(CapabilityError) as denied:
        rt.pipeline.invoke('projects.archive', {}, actor=agent, project_id=pid, idempotency_key='k')
    assert denied.value.code is ErrorCode.FORBIDDEN


def test_the_v1_migration_is_idempotent(rt):
    from feid_quality.platform.persistence.schema import utc_now
    from feid_quality.shared_kernel.artifacts import ArtifactType, LifecycleStatus
    now = utc_now()
    project = projects.Project('p-1', 'Viejo', '', LifecycleStatus.ARCHIVED, {}, 1, 'm', now, 'm', now)
    counters = [projects.CodeCounter('p-1', ArtifactType.REQUIREMENT, 'HU', 5)]
    with rt.engine.begin() as connection:
        assert projects.migrate_project(connection, project, counters) == 'new'
        assert projects.migrate_project(connection, project, counters) == 'unchanged'
        assert projects.next_codes(connection, 'p-1', ArtifactType.REQUIREMENT) == ['HU-005']
