"""E3: every capability call goes through the same chain: policy, contract, one transaction, versions,
audit and outbox."""

import pytest

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from pydantic import BaseModel

from feid_quality.bootstrap.runtime import build_runtime, schema
from feid_quality.capabilities import Capability, CapabilityError, ErrorCode
from feid_quality.modules.governance.api import Actor, ActorKind, AutonomyLevel, list_audit_events
from feid_quality.modules.projects.api import create_project
from feid_quality.modules.traceability.api import artifact_history
from feid_quality.platform.persistence.engine import memory_url
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

HUMAN = Actor('human-1', ActorKind.HUMAN, 'Tester')
AGENT = Actor('agent-1', ActorKind.AGENT, 'Agente', autonomy_level=AutonomyLevel.ACT_REVERSIBLE)


class NoteIn(BaseModel):
    text: str
    fail: bool = False


class NoteOut(BaseModel):
    id: str
    version: int


def _create_note(ctx, data):
    ctx.record_version('NOTE', 'note-1', 1, {'text': data.text})
    ctx.emit('note.created', 'NOTE', 'note-1', {'text': data.text})
    if data.fail:
        raise NotFound('No existe la nota de origen.')
    return {'id': 'note-1', 'version': 1}


def _sneaky_read(ctx, data):
    ctx.emit('note.created', 'NOTE', 'note-1')   # a READ capability must never write
    return {'id': 'x', 'version': 1}


@pytest.fixture
def runtime():
    rt = build_runtime(memory_url())
    rt.registry.register(Capability('notes.create', 'Crea una nota', EffectClass.WRITE, NoteIn, NoteOut,
                                    _create_note, events=('note.created',)))
    rt.registry.register(Capability('notes.sneak', 'Lee', EffectClass.READ, NoteIn, NoteOut, _sneaky_read))
    rt.registry.register(Capability('notes.approve', 'Aprueba', EffectClass.APPROVE, NoteIn, NoteOut, _create_note))
    rt.registry.register(Capability('notes.run', 'Ejecuta', EffectClass.EXECUTE, NoteIn, NoteOut, _create_note))
    return rt


def audit(rt):
    with rt.engine.connect() as connection:
        return list_audit_events(connection, limit=50)


def test_migrations_match_the_declared_schema(runtime):
    with runtime.engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), schema()) == []


def test_a_write_commits_version_audit_and_event_together(runtime):
    with runtime.engine.begin() as connection:
        create_project(connection, name='Notas', by=HUMAN.id, at=utc_now(), project_id='p1')
    delivered = []
    runtime.events.subscribe('note.created', delivered.append)
    out = runtime.pipeline.invoke('notes.create', {'text': 'hola'}, actor=HUMAN, project_id='p1')
    assert out == {'id': 'note-1', 'version': 1}
    with runtime.engine.connect() as connection:
        assert [v.snapshot for v in artifact_history(connection, 'NOTE', 'note-1')] == [{'text': 'hola'}]
    assert [e['payload'] for e in delivered] == [{'text': 'hola'}]
    event = audit(runtime)[0]
    assert (event.outcome.value, event.artifact_id, event.artifact_version, event.project_id) == \
        ('SUCCESS', 'note-1', 1, 'p1')


def test_a_failed_write_leaves_nothing_but_its_audit_event(runtime):
    with pytest.raises(CapabilityError) as caught:
        runtime.pipeline.invoke('notes.create', {'text': 'x', 'fail': True}, actor=HUMAN)
    assert caught.value.code is ErrorCode.NOT_FOUND
    with runtime.engine.connect() as connection:
        assert artifact_history(connection, 'NOTE', 'note-1') == []
    assert runtime.events.dispatch_pending(runtime.engine) == 0
    assert audit(runtime)[0].outcome.value == 'ERROR'


def test_contract_errors_carry_their_path(runtime):
    with pytest.raises(CapabilityError) as caught:
        runtime.pipeline.invoke('notes.create', {'text': 5}, actor=HUMAN)
    assert caught.value.code is ErrorCode.VALIDATION_ERROR and caught.value.errors[0]['path'] == '$.text'


def test_a_read_capability_cannot_persist_anything(runtime):
    with pytest.raises(CapabilityError) as caught:
        runtime.pipeline.invoke('notes.sneak', {'text': 'x'}, actor=HUMAN)
    assert caught.value.code is ErrorCode.INTERNAL
    assert runtime.events.dispatch_pending(runtime.engine) == 0


def test_agents_never_approve_and_are_audited_as_denied(runtime):
    with pytest.raises(CapabilityError) as caught:
        runtime.pipeline.invoke('notes.approve', {'text': 'x'}, actor=AGENT, idempotency_key='k')
    assert caught.value.code is ErrorCode.FORBIDDEN
    assert audit(runtime)[0].outcome.value == 'DENIED'


def test_a_proposing_agent_needs_approval_to_execute(runtime):
    proposer = Actor('agent-2', ActorKind.AGENT, 'Agente', autonomy_level=AutonomyLevel.PROPOSE)
    with pytest.raises(CapabilityError) as caught:
        runtime.pipeline.invoke('notes.run', {'text': 'x'}, actor=proposer, idempotency_key='k')
    assert caught.value.code is ErrorCode.APPROVAL_REQUIRED


def test_agent_writes_need_an_idempotency_key_and_replay_it(runtime):
    with pytest.raises(CapabilityError) as caught:
        runtime.pipeline.invoke('notes.create', {'text': 'x'}, actor=AGENT)
    assert caught.value.errors[0]['path'] == '$.idempotency_key'
    first = runtime.pipeline.invoke('notes.create', {'text': 'x'}, actor=AGENT, idempotency_key='k1')
    again = runtime.pipeline.invoke('notes.create', {'text': 'x'}, actor=AGENT, idempotency_key='k1')
    assert first == again
    with runtime.engine.connect() as connection:
        assert len(artifact_history(connection, 'NOTE', 'note-1')) == 1   # applied once
    assert audit(runtime)[0].details.get('replayed') is True


def test_the_catalog_exposes_json_schemas(runtime):
    entry = next(c for c in runtime.registry.catalog() if c['id'] == 'governance.audit.list')
    assert entry['effect'] == 'READ' and 'limit' in entry['input_schema']['properties']


def test_a_project_that_does_not_exist_is_said_so(runtime):
    with pytest.raises(CapabilityError) as caught:
        runtime.pipeline.invoke('notes.create', {'text': 'x'}, actor=HUMAN, project_id='gone')
    assert caught.value.code is ErrorCode.NOT_FOUND and 'proyecto' in caught.value.message
    with runtime.engine.connect() as connection:
        assert artifact_history(connection, 'NOTE', 'note-1') == []
