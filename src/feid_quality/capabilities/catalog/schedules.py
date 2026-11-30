"""Schedule capabilities (execution, E6.3c-2): when a workflow runs on its own, and what
the scheduler process calls: it takes each due schedule, which moves on before it runs, and reports what came of it."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.projects import api as projects
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

SCHEDULE = ArtifactType.SCHEDULE.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ScheduleOut(BaseModel):
    id: str
    project_id: str
    workflow_id: str
    frequency: str
    time: str | None
    weekday: int
    run_at: str | None
    interval_minutes: int | None
    timezone: str
    enabled: bool
    missed_policy: str
    next_run_at: dt.datetime | None
    last_trigger_at: dt.datetime | None
    last_missed_at: dt.datetime | None
    last_outcome: str
    attributes: dict
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def _out(s: execution.Schedule) -> ScheduleOut:
    values = {k: getattr(s, k) for k in ScheduleOut.model_fields}
    values.update(frequency=s.frequency.value, missed_policy=s.missed_policy.value)
    return ScheduleOut(**values)


def _schedule(ctx: CapabilityContext, schedule_id: str) -> execution.Schedule:
    found = execution.get_schedule(ctx.connection, schedule_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Programación inexistente', schedule_id=schedule_id)
    return found


def _check_workflow(ctx: CapabilityContext, workflow_id: str) -> None:
    found = materialization.get_workflow(ctx.connection, workflow_id)
    if found is None or found.project_id != ctx.project_id:
        raise InvalidValue('Flujo inexistente')


class CreateInput(_Input):
    id: str | None = Field(None, max_length=36)
    workflow_id: str = Field(..., max_length=36)
    frequency: str = Field(..., description='daily, weekdays, weekly, once o interval')
    time: str | None = Field(None, max_length=5, description='HH:MM')
    weekday: int = Field(0, ge=0, le=6, description='0 = lunes')
    run_at: str | None = Field(None, max_length=32, description='AAAA-MM-DDTHH:MM, hora local de la zona')
    interval_minutes: int | None = None
    timezone: str = Field('UTC', max_length=64)
    enabled: bool = True
    missed_policy: str = 'run_once'
    next_run_at: dt.datetime | None = None
    last_trigger_at: dt.datetime | None = None
    last_missed_at: dt.datetime | None = None
    last_outcome: str = ''
    attributes: dict = {}


class UpdateInput(_Input):
    schedule_id: str = Field(..., max_length=36)
    workflow_id: str | None = Field(None, max_length=36)
    frequency: str | None = None
    time: str | None = Field(None, max_length=5)
    weekday: int | None = Field(None, ge=0, le=6)
    run_at: str | None = Field(None, max_length=32)
    interval_minutes: int | None = None
    timezone: str | None = Field(None, max_length=64)
    enabled: bool | None = None
    missed_policy: str | None = None
    next_run_at: dt.datetime | None = None
    last_trigger_at: dt.datetime | None = None
    last_missed_at: dt.datetime | None = None
    last_outcome: str | None = None
    attributes: dict | None = None


class ScheduleOutput(BaseModel):
    schedule: ScheduleOut


def _create(ctx: CapabilityContext, data: CreateInput) -> ScheduleOutput:
    _check_workflow(ctx, data.workflow_id)
    values = data.model_dump(exclude={'id'}, exclude_unset=True)
    values['workflow_id'] = data.workflow_id
    found = execution.create_schedule(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(),
                                      id=data.id, **values)
    ctx.touch(SCHEDULE, found.id)
    return ScheduleOutput(schedule=_out(found))


def _update(ctx: CapabilityContext, data: UpdateInput) -> ScheduleOutput:
    current = _schedule(ctx, data.schedule_id)
    values = {k: getattr(data, k) for k in data.model_fields_set - {'schedule_id'}}
    if values.get('workflow_id'):
        _check_workflow(ctx, values['workflow_id'])
    found = execution.update_schedule(ctx.connection, current.id, by=ctx.actor.id, at=utc_now(), **values)
    ctx.touch(SCHEDULE, found.id)
    return ScheduleOutput(schedule=_out(found))


class ScheduleRef(_Input):
    schedule_id: str = Field(..., max_length=36)


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: ScheduleRef) -> DeleteOutput:
    found = _schedule(ctx, data.schedule_id)
    execution.delete_schedule(ctx.connection, found.id)
    ctx.touch(SCHEDULE, found.id)
    return DeleteOutput(id=found.id)


class ListInput(_Input):
    pass


class ListOutput(BaseModel):
    schedules: list[ScheduleOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    return ListOutput(schedules=[_out(s) for s in execution.list_schedules(ctx.connection, ctx.project_id)])


class SetEnabledInput(ScheduleRef):
    enabled: bool


def _set_enabled(ctx: CapabilityContext, data: SetEnabledInput) -> ScheduleOutput:
    current = _schedule(ctx, data.schedule_id)
    found = execution.set_schedule_enabled(ctx.connection, current.id, data.enabled, by=ctx.actor.id, at=utc_now())
    ctx.touch(SCHEDULE, found.id)
    return ScheduleOutput(schedule=_out(found))


class OverviewRow(BaseModel):
    id: str
    workflow_id: str
    workflow: str | None = Field(description='El flujo; null si ya no existe')
    rule: str = Field(description='Cuándo corre, en palabras')
    enabled: bool
    next_run_at: dt.datetime | None
    last_trigger_at: dt.datetime | None
    last_outcome: str


class OverviewOutput(BaseModel):
    schedules: list[OverviewRow] = Field(description='Las más recientes primero')
    frequencies: dict[str, str]
    missed_policies: dict[str, str]
    weekdays: list[str] = Field(description='0 = lunes')
    scheduler_running: bool = Field(description='Las programaciones solo corren mientras haya un programador vivo')


def _overview(ctx: CapabilityContext, data: ListInput) -> OverviewOutput:
    titles = {w.id: w.title for w in materialization.list_workflows(ctx.connection, ctx.project_id)}
    rows = [OverviewRow(id=s.id, workflow_id=s.workflow_id, workflow=titles.get(s.workflow_id), rule=s.describe(),
                        enabled=s.enabled, next_run_at=s.next_run_at, last_trigger_at=s.last_trigger_at,
                        last_outcome=s.last_outcome)
            for s in execution.list_schedules(ctx.connection, ctx.project_id)]
    return OverviewOutput(schedules=rows, frequencies=execution.FREQUENCY_LABELS, weekdays=list(execution.WEEKDAYS),
                          missed_policies=execution.MISSED_POLICY_LABELS, scheduler_running=execution.scheduler_running())


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('execution.schedules.list', 'Lista las programaciones del proyecto.', EffectClass.READ, ListInput,
               ListOutput, _list, **_REF),
    Capability('execution.schedules.overview', 'Las programaciones del proyecto en palabras, con lo que se puede '
               'elegir y si hay un programador vivo.', EffectClass.READ, ListInput, OverviewOutput, _overview, **_REF),
    Capability('execution.schedules.set_enabled', 'Pausa o activa una programación; al activarla corre desde ahora.',
               EffectClass.WRITE, SetEnabledInput, ScheduleOutput, _set_enabled, **_REF),
    Capability('execution.schedules.create', 'Programa un flujo: diario, días hábiles, semanal, una vez o cada N '
               'minutos, en una zona horaria.', EffectClass.WRITE, CreateInput, ScheduleOutput, _create, **_REF),
    Capability('execution.schedules.update', 'Cambia una programación (también su próxima ejecución y lo que pasó '
               'en la última).', EffectClass.WRITE, UpdateInput, ScheduleOutput, _update, **_REF),
    Capability('execution.schedules.delete', 'Elimina una programación.', EffectClass.WRITE, ScheduleRef,
               DeleteOutput, _delete, **_REF),
]


class SchedulerStatusInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SchedulerStatusOutput(BaseModel):
    running: bool = Field(description='Las programaciones solo corren mientras haya un programador vivo')


def _scheduler_status(ctx: CapabilityContext, data: SchedulerStatusInput) -> SchedulerStatusOutput:
    return SchedulerStatusOutput(running=execution.scheduler_running())


CAPABILITIES += [
    Capability('execution.scheduler.status', 'Si el programador de esta instalación está vivo.', EffectClass.READ,
               SchedulerStatusInput, SchedulerStatusOutput, _scheduler_status),
]


# --------------------------------------------------------------------------- what the scheduler process calls

class TakeInput(_Input):
    grace_seconds: int = Field(120, ge=1, le=86400, description='Más tarde que esto cuenta como perdida')


class Taken(BaseModel):
    schedule_id: str
    project_id: str
    workflow_id: str
    run: bool = Field(description='Si corre ahora; si no, quedó omitida')


class TakeOutput(BaseModel):
    taken: Taken | None = Field(description='La que más esperaba, ya movida a su próxima vez; null: no hay vencidas')


def _take(ctx: CapabilityContext, data: TakeInput) -> TakeOutput:
    def disabled(project_id: str) -> bool:
        project = projects.get_project(ctx.connection, project_id)
        return project is None or not project.is_active
    found = execution.take_due_schedule(ctx.connection, at=utc_now(), grace_seconds=data.grace_seconds, project_disabled=disabled)
    if found is None:
        return TakeOutput(taken=None)
    schedule, runs, missed = found
    ctx.touch(SCHEDULE, schedule.id)
    execution.log_event('schedule.triggered', schedule=schedule.id, missed=missed, ran=runs)
    return TakeOutput(taken=Taken(schedule_id=schedule.id, project_id=schedule.project_id, workflow_id=schedule.workflow_id, run=runs))


class ReportInput(ScheduleRef):
    outcome: str = Field(..., max_length=2000, description='Qué pasó con su última ejecución')


class ReportOutput(BaseModel):
    reported: bool = Field(description='false: la programación se eliminó mientras corría')


def _report(ctx: CapabilityContext, data: ReportInput) -> ReportOutput:
    found = execution.report_schedule(ctx.connection, data.schedule_id, data.outcome)
    if found is not None:
        ctx.touch(SCHEDULE, found.id)
    return ReportOutput(reported=found is not None)


CAPABILITIES += [
    Capability('execution.scheduler.take', 'El programador toma la programación vencida que más esperaba (de cualquier '
               'proyecto): queda movida a su próxima vez y dice si corre.', EffectClass.WRITE, TakeInput, TakeOutput, _take),
    Capability('execution.scheduler.report', 'El programador deja dicho qué pasó con una programación que corrió.',
               EffectClass.WRITE, ReportInput, ReportOutput, _report),
]
