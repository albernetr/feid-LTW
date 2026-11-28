"""Exploration capabilities (E6.2b-2a): the workbench history. Every record belongs to the acting person's own
session, in the given project or in the loose one (no project); nobody else sees it (scope USER)."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.exploration import api as exploration
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability

RECORD = ArtifactType.EXPLORATION_RECORD.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RecordOut(BaseModel):
    id: str
    session_id: str
    project_id: str | None
    kind: str = Field(description='HTTP, UI o CONVERSATION: de qué sesión es')
    position: int
    occurred_at: dt.datetime
    request: dict
    response: dict
    summary: dict
    starred: bool
    note: str


def _out(item: exploration.ExplorationRecord, session: exploration.ExplorationSession) -> RecordOut:
    return RecordOut(id=item.id, session_id=item.session_id, project_id=session.project_id, kind=session.kind.value,
                     position=item.position,
                     occurred_at=item.occurred_at, request=item.request, response=item.response,
                     summary=item.summary, starred=item.starred, note=item.note)


class AddInput(_Input):
    id: str | None = Field(None, max_length=36)
    kind: str = Field('HTTP', description='HTTP, UI o CONVERSATION')
    request: dict = Field(..., description='Lo enviado, tal como se escribió ({{secret:...}} sigue siendo referencia)')
    response: dict = {}
    summary: dict = Field({}, description='key, name, status, http_status, duration_ms, error')


class RecordOutput(BaseModel):
    record: RecordOut


def _add(ctx: CapabilityContext, data: AddInput) -> RecordOutput:
    item = exploration.record(ctx.connection, owner_id=ctx.actor.id, project_id=ctx.project_id, kind=data.kind,
                              request=data.request, response=data.response, summary=data.summary, at=utc_now(),
                              id=data.id)
    ctx.touch(RECORD, item.id)
    return RecordOutput(record=_out(item, exploration.get_session(ctx.connection, item.session_id)))


class ListInput(_Input):
    query: str = Field('', max_length=255, description='Busca en la petición (método y URL) y en el nombre')
    limit: int = Field(200, ge=1, le=1000)
    include_loose: bool = Field(True, description='También lo probado sin proyecto')
    kind: exploration.SessionKind | None = Field(None, description='Solo de un tipo de sesión; vacío, todos')


class ListOutput(BaseModel):
    records: list[RecordOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = exploration.history(ctx.connection, owner_id=ctx.actor.id, project_id=ctx.project_id,
                                include_loose=data.include_loose, query=data.query, limit=data.limit, kind=data.kind)
    return ListOutput(records=[_out(item, session) for item, session in found])


class StarInput(_Input):
    record_id: str = Field(..., max_length=36)
    starred: bool


def _star(ctx: CapabilityContext, data: StarInput) -> RecordOutput:
    item = exploration.set_star(ctx.connection, data.record_id, owner_id=ctx.actor.id, starred=data.starred)
    ctx.touch(RECORD, item.id)
    return RecordOutput(record=_out(item, exploration.get_session(ctx.connection, item.session_id)))


class RecordRef(_Input):
    record_id: str = Field(..., max_length=36)


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: RecordRef) -> DeleteOutput:
    item = exploration.delete_record(ctx.connection, data.record_id, owner_id=ctx.actor.id)
    ctx.touch(RECORD, item.id)
    return DeleteOutput(id=item.id)


class ClearInput(_Input):
    include_loose: bool = True
    kind: exploration.SessionKind | None = None


class ClearOutput(BaseModel):
    removed: int


def _clear(ctx: CapabilityContext, data: ClearInput) -> ClearOutput:
    return ClearOutput(removed=exploration.clear_history(ctx.connection, owner_id=ctx.actor.id,
                                                         project_id=ctx.project_id, include_loose=data.include_loose,
                                                         kind=data.kind))


CAPABILITIES = [
    Capability('exploration.records.list', 'Lista el historial propio del banco de trabajo (lo más reciente '
               'primero), en el proyecto y lo suelto.', EffectClass.READ, ListInput, ListOutput, _list),
    Capability('exploration.records.add', 'Guarda un envío sin guardar como registro de exploración; conserva los '
               'últimos 300 sin estrella.', EffectClass.WRITE, AddInput, RecordOutput, _add),
    Capability('exploration.records.star', 'Marca o desmarca un registro: los marcados no se descartan.',
               EffectClass.WRITE, StarInput, RecordOutput, _star),
    Capability('exploration.records.delete', 'Elimina un registro del historial propio.', EffectClass.WRITE,
               RecordRef, DeleteOutput, _delete),
    Capability('exploration.records.clear', 'Vacía el historial propio, salvo lo marcado con estrella.',
               EffectClass.WRITE, ClearInput, ClearOutput, _clear),
]
