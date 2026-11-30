"""Suite capabilities (test_design, E6.3c-1): a v1 «Suite», workflows and implementations run together for one
combined result."""
from __future__ import annotations

import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .specification_records import last_run_data, latest_decisive, runs_of

SUITE = ArtifactType.TEST_SUITE.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class MemberIn(_Input):
    member_type: str = Field(..., description='WORKFLOW o IMPLEMENTATION')
    member_id: str = Field(..., max_length=36)


class SuiteOut(BaseModel):
    id: str
    project_id: str
    title: str
    version: int
    environment_id: str | None
    on_failure: str
    members: list[MemberIn]
    attributes: dict
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def _out(s: test_design.TestSuite) -> SuiteOut:
    return SuiteOut(id=s.id, project_id=s.project_id, title=s.title, version=s.version, environment_id=s.environment_id,
                    on_failure=s.on_failure.value, attributes=s.attributes, created_by=s.created_by,
                    created_at=s.created_at, updated_by=s.updated_by, updated_at=s.updated_at,
                    members=[MemberIn(member_type=m.member_type.value, member_id=m.member_id) for m in s.members])


def _suite(ctx: CapabilityContext, suite_id: str) -> test_design.TestSuite:
    found = test_design.get_suite(ctx.connection, suite_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Suite inexistente', suite_id=suite_id)
    return found


def _check_members(ctx: CapabilityContext, members: list[MemberIn]) -> None:
    for index, member in enumerate(members, 1):
        kind = member.member_type.upper()
        found = materialization.get_workflow(ctx.connection, member.member_id) if kind == 'WORKFLOW' else \
            materialization.get_implementation(ctx.connection, member.member_id) if kind == 'IMPLEMENTATION' else None
        if found is None:
            if kind not in ('WORKFLOW', 'IMPLEMENTATION'):
                raise InvalidValue(f'Miembro {index}: tipo inválido')
            raise InvalidValue(f'Miembro {index}: {"flujo" if kind == "WORKFLOW" else "caso"} inexistente')
        if found.project_id != ctx.project_id:
            raise InvalidValue(f'Miembro {index}: no pertenece al proyecto activo')


def _check_environment(ctx: CapabilityContext, environment_id: str | None, members) -> None:
    """Its loose cases run in the suite's environment: it must exist in the project, and it is required when the
    suite has any loose case."""
    if environment_id:
        found = execution.get_environment(ctx.connection, environment_id)
        if found is None:
            raise InvalidValue('Ambiente inexistente')
        if found.project_id != ctx.project_id:
            raise InvalidValue('El ambiente no pertenece al proyecto activo')
    elif any(m.member_type.upper() == 'IMPLEMENTATION' for m in members or []):
        raise InvalidValue('Elige un ambiente: lo necesitan los casos sueltos del grupo')


def _first_version(ctx: CapabilityContext, suite_id: str) -> int:
    history = traceability.artifact_history(ctx.connection, SUITE, suite_id)
    return history[-1].version + 1 if history else 1


def _versioned(ctx: CapabilityContext, before, after, summary: str) -> None:
    if before is not None and after.version == before.version:
        ctx.touch(SUITE, after.id, after.version)
        return
    ctx.record_version(SUITE, after.id, after.version, after.snapshot(), summary)
    ctx.emit('test_suite.saved', SUITE, after.id, {'version': after.version})


class CreateInput(_Input):
    id: str | None = Field(None, max_length=36)
    title: str = Field(..., max_length=250)
    members: list[MemberIn]
    environment_id: str | None = Field(None, max_length=36, description='Donde corren sus casos sueltos')
    on_failure: str = Field('CONTINUE', description='CONTINUE o STOP')
    attributes: dict = {}


class UpdateInput(_Input):
    suite_id: str = Field(..., max_length=36)
    title: str | None = Field(None, max_length=250)
    members: list[MemberIn] | None = None
    environment_id: str | None = Field(None, max_length=36)
    on_failure: str | None = None
    attributes: dict | None = None


class SuiteOutput(BaseModel):
    suite: SuiteOut


def _values(data: BaseModel, given: set[str]) -> dict:
    values = {k: getattr(data, k) for k in ('title', 'environment_id', 'on_failure', 'attributes') if k in given}
    if 'members' in given:
        values['members'] = [m.model_dump() for m in data.members or []]
    return values


def _create(ctx: CapabilityContext, data: CreateInput) -> SuiteOutput:
    _check_members(ctx, data.members)
    _check_environment(ctx, data.environment_id, data.members)
    suite_id = data.id or str(uuid.uuid4())
    suite = test_design.create_suite(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(),
                                     id=suite_id, version=_first_version(ctx, suite_id),   # back with the same id
                                     **_values(data, set(type(data).model_fields) - {'id'}))
    _versioned(ctx, None, suite, 'Suite creada')
    return SuiteOutput(suite=_out(suite))


def _update(ctx: CapabilityContext, data: UpdateInput) -> SuiteOutput:
    current = _suite(ctx, data.suite_id)
    given = data.model_fields_set - {'suite_id'}
    if 'members' in given:
        _check_members(ctx, data.members or [])
    if given & {'members', 'environment_id'}:
        members = data.members if 'members' in given else [
            MemberIn(member_type=m.member_type.value, member_id=m.member_id) for m in current.members]
        _check_environment(ctx, data.environment_id if 'environment_id' in given else current.environment_id,
                           members)
    before, after = test_design.update_suite(ctx.connection, current.id, by=ctx.actor.id, at=utc_now(),
                                             **_values(data, given))
    _versioned(ctx, before, after, 'Suite actualizada')
    return SuiteOutput(suite=_out(after))


class SuiteRef(_Input):
    suite_id: str = Field(..., max_length=36)


def _get(ctx: CapabilityContext, data: SuiteRef) -> SuiteOutput:
    found = _suite(ctx, data.suite_id)
    ctx.touch(SUITE, found.id, found.version)
    return SuiteOutput(suite=_out(found))


class ListInput(_Input):
    pass


class ListOutput(BaseModel):
    suites: list[SuiteOut] = Field(description='Las más recientes primero')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    return ListOutput(suites=[_out(s) for s in test_design.list_suites(ctx.connection, ctx.project_id)])


class DeleteOutput(BaseModel):
    id: str
    title: str


def _delete(ctx: CapabilityContext, data: SuiteRef) -> DeleteOutput:
    found = _suite(ctx, data.suite_id)
    test_design.delete_suite(ctx.connection, found.id)
    ctx.touch(SUITE, found.id, found.version)
    ctx.emit('test_suite.deleted', SUITE, found.id, {'title': found.title})
    return DeleteOutput(id=found.id, title=found.title)


class OverviewRow(BaseModel):
    id: str
    title: str
    flows: int
    cases: int
    environment: str | None = Field(description='Donde corren sus casos sueltos')
    on_failure: str
    last_run: dict | None = Field(description='{id, status, started_at} de su última ejecución con resultado')
    created_by: str


class OverviewOutput(BaseModel):
    suites: list[OverviewRow] = Field(description='Las más recientes primero')


def _overview(ctx: CapabilityContext, data: ListInput) -> OverviewOutput:
    environments = {e.id: e.name for e in execution.list_environments(ctx.connection, ctx.project_id)}
    last = latest_decisive(runs_of(ctx.connection, ctx.project_id, execution.TargetType.SUITE))
    rows = []
    for s in test_design.list_suites(ctx.connection, ctx.project_id):
        flows = sum(m.member_type.value == 'WORKFLOW' for m in s.members)
        rows.append(OverviewRow(id=s.id, title=s.title, flows=flows, cases=len(s.members) - flows,
                                environment=environments.get(s.environment_id), on_failure=s.on_failure.value,
                                last_run=last_run_data(last.get(s.id)),
                                created_by=s.attributes.get('created_by') or s.created_by))
    return OverviewOutput(suites=rows)


_REF = dict(requires_project=True)
_EVENTS = ('test_suite.saved', 'test_suite.deleted')
CAPABILITIES = [
    Capability('test_design.suites.list', 'Lista las suites del proyecto.', EffectClass.READ, ListInput, ListOutput,
               _list, **_REF),
    Capability('test_design.suites.overview', 'Las suites del proyecto con lo que juntan y su último resultado.',
               EffectClass.READ, ListInput, OverviewOutput, _overview, **_REF),
    Capability('test_design.suites.get', 'Devuelve una suite con sus miembros.', EffectClass.READ, SuiteRef,
               SuiteOutput, _get, **_REF),
    Capability('test_design.suites.create', 'Crea una suite: flujos y casos que corren juntos, en orden.',
               EffectClass.WRITE, CreateInput, SuiteOutput, _create, events=_EVENTS, **_REF),
    Capability('test_design.suites.update', 'Cambia una suite: nombre, miembros, ambiente o política.',
               EffectClass.WRITE, UpdateInput, SuiteOutput, _update, events=_EVENTS, **_REF),
    Capability('test_design.suites.delete', 'Elimina una suite.', EffectClass.WRITE, SuiteRef, DeleteOutput, _delete,
               events=_EVENTS, **_REF),
]
