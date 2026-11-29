"""Capabilities of the records moved from the v1 as they were (CR-12, CR-15, CR-16, CR-18, CR-19, CR-25, CR-27):
list, get, create, update and delete for each kind, through its module facade. A record of a project needs
the project; an installation record (a setting, a user, a model profile, a sequence) does not."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.exploration import api as exploration
from feid_quality.modules.governance import api as governance
from feid_quality.modules.projects import api as projects
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RecordOut(BaseModel):
    id: str
    project_id: str | None
    name: str
    attributes: dict
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


class RecordRef(_Input):
    record_id: str = Field(..., max_length=255)


class ListInput(_Input):
    pass


class CreateInput(_Input):
    id: str | None = Field(None, max_length=255)
    name: str = Field('', max_length=255)
    attributes: dict = {}


class UpdateInput(_Input):
    record_id: str = Field(..., max_length=255)
    name: str | None = Field(None, max_length=255)
    attributes: dict | None = None


class RecordOutput(BaseModel):
    record: RecordOut


class ListOutput(BaseModel):
    records: list[RecordOut] = Field(description='Los más recientes primero')


class DeleteOutput(BaseModel):
    id: str


def _family(facade, noun: str, one: str, artifact: str, scoped: bool, label: str, prefix: str,
            hidden: tuple[str, ...] = ()) -> list[Capability]:
    get, listed = getattr(facade, f"get_{one}"), getattr(facade, f"list_{noun}")
    create, change, remove = (getattr(facade, f"{verb}_{one}") for verb in ("create", "update", "delete"))

    def out(r) -> RecordOut:
        attributes = {k: ("***" if k in hidden else v) for k, v in r.attributes.items()}
        if r.id in hidden:
            attributes = {k: '***' for k in attributes}
        return RecordOut(id=r.id, project_id=r.project_id, name=r.name, attributes=attributes,
                         revision=r.revision, created_by=r.created_by, created_at=r.created_at,
                         updated_by=r.updated_by, updated_at=r.updated_at)

    def own(ctx: CapabilityContext, record_id: str):
        found = get(ctx.connection, record_id)
        if found is None or (scoped and found.project_id != ctx.project_id):
            raise NotFound(f'{label.capitalize()} inexistente', record_id=record_id)
        return found

    def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
        return ListOutput(records=[out(r) for r in listed(ctx.connection, ctx.project_id if scoped else None)])

    def _get(ctx: CapabilityContext, data: RecordRef) -> RecordOutput:
        found = own(ctx, data.record_id)
        ctx.touch(artifact, found.id, found.revision)
        return RecordOutput(record=out(found))

    def _create(ctx: CapabilityContext, data: CreateInput) -> RecordOutput:
        found = create(ctx.connection, by=ctx.actor.id, at=utc_now(), id=data.id, name=data.name,
                       attributes=data.attributes, project_id=ctx.project_id if scoped else None)
        ctx.touch(artifact, found.id, found.revision)
        return RecordOutput(record=out(found))

    def _update(ctx: CapabilityContext, data: UpdateInput) -> RecordOutput:
        current = own(ctx, data.record_id)
        values = {k: getattr(data, k) for k in data.model_fields_set - {'record_id'}}
        found = change(ctx.connection, current.id, by=ctx.actor.id, at=utc_now(), **values)
        ctx.touch(artifact, found.id, found.revision)
        return RecordOutput(record=out(found))

    def _delete(ctx: CapabilityContext, data: RecordRef) -> DeleteOutput:
        found = own(ctx, data.record_id)
        remove(ctx.connection, found.id)
        ctx.touch(artifact, found.id)
        return DeleteOutput(id=found.id)

    ref = dict(requires_project=scoped)
    return [
        Capability(f'{prefix}.list', f'Lista: {label} (los más recientes primero).', EffectClass.READ, ListInput,
                   ListOutput, _list, **ref),
        Capability(f'{prefix}.get', f'Devuelve un(a) {label}.', EffectClass.READ, RecordRef, RecordOutput, _get, **ref),
        Capability(f'{prefix}.create', f'Registra un(a) {label}.', EffectClass.WRITE, CreateInput, RecordOutput,
                   _create, **ref),
        Capability(f'{prefix}.update', f'Cambia un(a) {label}.', EffectClass.WRITE, UpdateInput, RecordOutput,
                   _update, **ref),
        Capability(f'{prefix}.delete', f'Elimina un(a) {label}. Irreversible.', EffectClass.DESTRUCTIVE, RecordRef,
                   DeleteOutput, _delete, **ref),
    ]


CAPABILITIES = [
    *_family(projects, 'features', 'feature', ArtifactType.FEATURE.value, True, 'funcionalidad', 'projects.features', ()),
    *_family(projects, 'sequences', 'sequence', ArtifactType.SEQUENCE.value, False, 'consecutivo', 'projects.sequences', ()),
    *_family(execution, 'datasets', 'dataset', ArtifactType.DATASET.value, True, 'conjunto de datos', 'execution.datasets', ()),
    *_family(exploration, 'taps', 'tap', ArtifactType.TAP.value, True, 'tap de observación', 'exploration.taps', ()),
    *_family(exploration, 'interfaces', 'interface', ArtifactType.OBSERVED_INTERFACE.value, True, 'interfaz observada', 'exploration.interfaces', ()),
    *_family(exploration, 'conversations', 'conversation', ArtifactType.CONVERSATION_EXPLORATION.value, True, 'exploración de conversación', 'exploration.conversations', ()),
    *_family(governance, 'model_profiles', 'model_profile', ArtifactType.MODEL_PROFILE.value, False, 'perfil de modelo', 'governance.model_profiles', ()),
    *_family(governance, 'users', 'user', ArtifactType.USER_ACCOUNT.value, False, 'usuario', 'governance.users', ('password', 'password_hash', 'salt')),
    *_family(governance, 'settings', 'setting', ArtifactType.SETTING.value, False, 'ajuste', 'governance.settings', ('agent_token',)),
]
