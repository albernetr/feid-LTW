"""Looking through the execution history and keeping it at bay (CR-21): its entries, filtered and by pages, and its
retention — what it would remove, and removing it with its evidence files. Of the active project, or of every project
without one. What one entry holds is in `history`."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.defects import api as defects
from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.modules.projects import api as projects
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability
from .projects import EVIDENCE_DISCARDED, PROJECT


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ListInput(_Input):
    status: Literal['passed', 'failed', 'error', 'cancelled', 'skipped'] | None = None
    kind: Literal['api', 'ui', 'suite', 'suite_group', 'capture'] | None = Field(
        None, description='suite es un flujo y suite_group una suite; capture, una captura a mano')
    text: str = Field('', max_length=255, description='Parte del nombre')
    oldest_first: bool = False
    offset: int = Field(0, ge=0)
    limit: int = Field(50, ge=1, le=500)


class EntryOut(BaseModel):
    id: str
    project_id: str
    project: str
    kind: str
    name: str
    status: str | None
    started_at: dt.datetime
    executed_by: str | None
    executed_by_name: str
    http_status: int | None
    duration_ms: float | None
    error: str
    parts: int | None = Field(description='Cuántos pasos o miembros corrió un flujo o una suite')
    workflow: str = Field(description='El flujo del que fue un paso')


class ListOutput(BaseModel):
    entries: list[EntryOut]
    matching: int = Field(description='Cuántas cumplen el filtro')
    total: int = Field(description='Cuántas hay en el historial')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    outcome = execution.Outcome(data.status.upper()) if data.status else None
    found, matching, total = execution.find_history(
        ctx.connection, ctx.project_id, outcome=outcome, kind=data.kind, text=data.text,
        oldest_first=data.oldest_first, offset=data.offset, limit=data.limit)
    names = governance.actor_names(ctx.connection)
    owners = {p.id: p.name for p in projects.list_projects(ctx.connection)}
    return ListOutput(matching=matching, total=total, entries=[EntryOut(
        id=e.id, project_id=e.project_id, project=owners.get(e.project_id, ''), kind=e.kind, name=e.name,
        status=e.outcome.value.lower() if e.outcome else None, started_at=e.started_at, executed_by=e.executed_by,
        executed_by_name=names.of(e.executed_by), http_status=e.http_status, duration_ms=e.duration_ms, error=e.error,
        parts=e.parts, workflow=e.workflow) for e in found])


# --------------------------------------------------------------------------- retention

class RetentionInput(_Input):
    older_than_days: int = Field(description='Se eliminan las anteriores a estos días')
    keep_at_most: int = Field(1000, description='De cada proyecto, se eliminan las que pasen de estas (las más nuevas '
                                                'quedan)')


class PurgeOutput(BaseModel):
    entries: int = Field(description='Lo que se ejecutó por su cuenta: un caso, un flujo o una suite enteros, una captura')
    executions: int = Field(description='Las ejecuciones que llevan dentro')
    files: int = Field(description='Los archivos de evidencia que había en el equipo')
    kept_for_defects: int = Field(description='Las que quedan porque un defecto abierto se detectó en ellas')


def _plan(ctx: CapabilityContext, data: RetentionInput) -> list[execution.Purge]:
    owners = [ctx.project_id] if ctx.project_id else [p.id for p in projects.list_projects(ctx.connection)]
    open_defects = {d.detection.execution_id for owner in owners for d in defects.find(ctx.connection, owner)
                    if d.is_open and d.detection.execution_id}
    return execution.plan_purge(ctx.connection, execution.Retention(data.older_than_days, data.keep_at_most),
                                ctx.project_id, now=utc_now(), protected_executions=open_defects)


def _summary(planned: list[execution.Purge]) -> PurgeOutput:
    return PurgeOutput(entries=sum(p.entries for p in planned), executions=sum(len(p.execution_ids) for p in planned),
                       files=sum(execution.evidence_size(f) is not None for p in planned for f in p.files),
                       kept_for_defects=sum(p.kept for p in planned))


def _preview(ctx: CapabilityContext, data: RetentionInput) -> PurgeOutput:
    return _summary(_plan(ctx, data))


def _purge(ctx: CapabilityContext, data: RetentionInput) -> PurgeOutput:
    planned = _plan(ctx, data)
    summary = _summary(planned)
    execution.purge_history(ctx.connection, planned)
    for p in planned:
        if p.files:   # the files go once the rows are gone for good
            ctx.emit(EVIDENCE_DISCARDED, PROJECT, p.project_id, {'storage_paths': list(p.files)})
    return summary


CAPABILITIES = [
    Capability('execution.history.list', 'El historial de ejecuciones, filtrado y por páginas: cada ejecución y cada '
               'flujo o suite que terminó. Del proyecto, o de todos si no se indica uno.', EffectClass.READ, ListInput,
               ListOutput, _list),
    Capability('execution.history.purge_preview', 'Lo que la retención eliminaría del historial.', EffectClass.READ,
               RetentionInput, PurgeOutput, _preview),
    Capability('execution.history.purge', 'Elimina del historial lo anterior a N días y lo que pase de un máximo, con '
               'sus archivos de evidencia. Conserva lo que un defecto abierto necesita. Irreversible.',
               EffectClass.DESTRUCTIVE, RetentionInput, PurgeOutput, _purge, events=(EVIDENCE_DISCARDED,)),
]
