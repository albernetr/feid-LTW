"""Variables and sequences (CR-18): what {{seq}}, {{uuid}}, {{now_*}} would be right now, the sequences of a project
({{seq:name}}) and the one the whole installation shares ({{seq}}). The rules of a sequence live in `projects`."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.projects import api as projects
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability

SEQUENCE = ArtifactType.SEQUENCE.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


# --------------------------------------------------------------------------- values nobody writes by hand

class VariableOut(BaseModel):
    name: str
    token: str = Field(description='Como se escribe en una petición')
    purpose: str
    value: str = Field(description='Lo que sería ahora mismo')


class BuiltinOutput(BaseModel):
    variables: list[VariableOut]


def _builtin(ctx: CapabilityContext, data: _Input) -> BuiltinOutput:
    values = {**execution.builtin_values(utc_now(), lambda: str(uuid.uuid4())), 'seq': _installation(ctx).text()}
    return BuiltinOutput(variables=[VariableOut(name=name, token='{{' + name + '}}', purpose=purpose, value=values[name])
                                    for name, purpose in execution.BUILTIN_VARIABLES.items()])


# --------------------------------------------------------------------------- sequences

class SequenceOut(BaseModel):
    id: str
    project_id: str | None
    name: str
    token: str = Field(description='Como se escribe en una petición')
    next_value: int
    next_text: str = Field(description='Lo que recibe el próximo que lo tome, con su formato')
    step: int
    format: str
    revision: int


class SequenceOutput(BaseModel):
    sequence: SequenceOut


class ListOutput(BaseModel):
    sequences: list[SequenceOut] = Field(description='Por nombre')


def _out(s: projects.Sequence) -> SequenceOut:
    own = {name: getattr(s, name) for name in SequenceOut.model_fields if name != 'next_text'}
    return SequenceOut(**own, next_text=s.text())


def _done(ctx: CapabilityContext, found: projects.Sequence) -> SequenceOutput:
    ctx.touch(SEQUENCE, found.id, found.revision)
    return SequenceOutput(sequence=_out(found))


def _installation(ctx: CapabilityContext) -> projects.Sequence:
    return projects.installation_sequence(ctx.connection, by=ctx.actor.id, at=utc_now())


def _global(ctx: CapabilityContext, data: _Input) -> SequenceOutput:
    return SequenceOutput(sequence=_out(_installation(ctx)))


class SetGlobalInput(_Input):
    next_value: int


def _set_global(ctx: CapabilityContext, data: SetGlobalInput) -> SequenceOutput:
    return _done(ctx, projects.set_installation_sequence(ctx.connection, data.next_value, by=ctx.actor.id,
                                                         at=utc_now()))


def _list(ctx: CapabilityContext, data: _Input) -> ListOutput:
    return ListOutput(sequences=[_out(s) for s in projects.list_sequences(ctx.connection, ctx.project_id)])


class CreateInput(_Input):
    name: str = Field(..., description='Lo que va en {{seq:nombre}}; único en el proyecto, sin distinguir mayúsculas')
    next_value: int = 1
    step: int = 1
    format: str = Field('', description='{n}, o {n:04} para completarlo con ceros, con texto alrededor (FAC-{n:04})')


def _create(ctx: CapabilityContext, data: CreateInput) -> SequenceOutput:
    return _done(ctx, projects.create_sequence(ctx.connection, project_id=ctx.project_id, by=ctx.actor.id, at=utc_now(),
                                               **data.model_dump()))


class SequenceRef(_Input):
    sequence_id: str = Field(..., max_length=36)


class UpdateInput(SequenceRef):
    next_value: int | None = None
    step: int | None = None
    format: str | None = None


def _update(ctx: CapabilityContext, data: UpdateInput) -> SequenceOutput:
    given = {k: v for k, v in data.model_dump(exclude={'sequence_id'}).items() if v is not None}
    return _done(ctx, projects.update_sequence(ctx.connection, data.sequence_id, project_id=ctx.project_id,
                                               by=ctx.actor.id, at=utc_now(), **given))


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: SequenceRef) -> DeleteOutput:
    found = projects.delete_sequence(ctx.connection, data.sequence_id, project_id=ctx.project_id)
    ctx.touch(SEQUENCE, found.id)
    return DeleteOutput(id=found.id)


class TakeInput(_Input):
    name: str = Field('', description='El de {{seq:nombre}}; vacío: el {{seq}} de la instalación')


class TakeOutput(BaseModel):
    value: str = Field(description='El valor, con su formato: nadie más lo recibe')


def _take(ctx: CapabilityContext, data: TakeInput) -> TakeOutput:
    return TakeOutput(value=projects.take_sequence(ctx.connection, ctx.project_id, data.name, by=ctx.actor.id,
                                                   at=utc_now()))


_OF_PROJECT = dict(requires_project=True)
CAPABILITIES = [
    Capability('execution.variables.builtin', 'Las variables que se calculan solas en cada envío y lo que serían ahora '
               'mismo.', EffectClass.READ, _Input, BuiltinOutput, _builtin),
    Capability('projects.sequences.global', 'El consecutivo {{seq}}, que comparte toda la instalación.',
               EffectClass.READ, _Input, SequenceOutput, _global),
    Capability('projects.sequences.set_global', 'Deja el próximo valor del consecutivo {{seq}}.', EffectClass.WRITE,
               SetGlobalInput, SequenceOutput, _set_global),
    Capability('projects.sequences.list', 'Los consecutivos con nombre del proyecto ({{seq:nombre}}).',
               EffectClass.READ, _Input, ListOutput, _list, **_OF_PROJECT),
    Capability('projects.sequences.create', 'Crea un consecutivo del proyecto con su inicio, su paso y su formato.',
               EffectClass.WRITE, CreateInput, SequenceOutput, _create, **_OF_PROJECT),
    Capability('projects.sequences.update', 'Cambia el próximo valor, el paso o el formato de un consecutivo del '
               'proyecto.', EffectClass.WRITE, UpdateInput, SequenceOutput, _update, **_OF_PROJECT),
    Capability('projects.sequences.delete', 'Elimina un consecutivo: quien lo vuelva a usar empieza en 1. Irreversible.',
               EffectClass.DESTRUCTIVE, SequenceRef, DeleteOutput, _delete, **_OF_PROJECT),
    Capability('projects.sequences.take', 'Toma el próximo valor de un consecutivo y lo avanza.', EffectClass.WRITE,
               TakeInput, TakeOutput, _take),
]
