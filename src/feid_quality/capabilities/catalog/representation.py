"""Representation capabilities: the catalog of field schemas. Without a project they act on the global library;
with one, on the schemas that project sees (global + its own)."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.representation import api as representation
from feid_quality.modules.requirements import api as requirements
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass

from ..context import CapabilityContext
from ..descriptor import Capability

SCHEMA = 'FIELD_SCHEMA'


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class FieldIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field_id: str | None = Field(None, max_length=36, description='Vacío para un campo nuevo')
    key: str = Field(..., max_length=64)
    label: str = Field(..., max_length=255)
    type: representation.AttributeType = representation.AttributeType.STRING
    required: bool = False
    description: str = ''
    length: int | None = Field(None, ge=1)
    allowed_values: list[str] | None = None
    item_type: representation.AttributeType | None = None
    properties: list['FieldIn'] | None = None


class SchemaOut(BaseModel):
    id: str
    key: str
    version: int
    name: str
    description: str
    artifact_type: str
    status: str
    project_id: str | None
    is_builtin: bool
    cloned_from: str | None
    fields: list[dict]
    capture_layout: dict | None
    records: int = Field(description='Registros capturados con esta versión')
    updated_by: str
    updated_at: dt.datetime


def _records(ctx: CapabilityContext, schema: representation.FieldSchema) -> int:
    if schema.artifact_type is ArtifactType.REQUIREMENT:
        return requirements.count_with_schema(ctx.connection, schema.key, schema.version)
    return 0   # test specifications and defects are still v1 records: they do not pin a version yet


def _out(ctx: CapabilityContext, s: representation.FieldSchema) -> SchemaOut:
    return SchemaOut(id=s.id, key=s.key, version=s.version, name=s.name, description=s.description,
                     artifact_type=s.artifact_type.value, status=s.status.value, project_id=s.project_id,
                     is_builtin=s.is_builtin, cloned_from=s.cloned_from, fields=[f.to_dict() for f in s.fields],
                     capture_layout=s.capture_layout, records=_records(ctx, s), updated_by=s.updated_by,
                     updated_at=s.updated_at)


def _fields(items: list[FieldIn] | None) -> list[dict] | None:
    return None if items is None else [i.model_dump(exclude_none=True) for i in items]


class ListInput(_Input):
    artifact_type: ArtifactType | None = None


class ListOutput(BaseModel):
    schemas: list[SchemaOut]


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    found = representation.list_schemas(ctx.connection, ctx.project_id, data.artifact_type)
    return ListOutput(schemas=[_out(ctx, s) for s in found])


class SchemaRef(_Input):
    key: str = Field(..., max_length=128)
    version: int | None = Field(None, ge=1, description='Vacío: la versión más reciente')


class GetOutput(BaseModel):
    field_schema: SchemaOut
    versions: list[int]


def _get(ctx: CapabilityContext, data: SchemaRef) -> dict:
    found = representation.get_schema(ctx.connection, ctx.project_id, data.key, data.version)
    ctx.touch(SCHEMA, found.id, found.version)
    versions = [s.version for s in representation.schema_versions(ctx.connection, ctx.project_id, data.key)]
    return {'field_schema': _out(ctx, found), 'versions': versions}


class CreateInput(_Input):
    artifact_type: ArtifactType
    name: str = Field(..., max_length=255)
    key: str | None = Field(None, max_length=64, description='Vacío: se deriva del nombre')
    description: str = ''
    fields: list[FieldIn] = Field(default_factory=list)
    capture_layout: dict | None = None


def _create(ctx: CapabilityContext, data: CreateInput) -> SchemaOut:
    created = representation.create_schema(
        ctx.connection, project_id=ctx.project_id, artifact_type=data.artifact_type, name=data.name, key=data.key,
        description=data.description, fields=_fields(data.fields), capture_layout=data.capture_layout,
        by=ctx.actor.id, at=utc_now())
    ctx.record_version(SCHEMA, created.id, created.version, created.content(), 'Esquema creado')
    return _out(ctx, created)


class CloneInput(SchemaRef):
    name: str | None = Field(None, max_length=255)


def _clone(ctx: CapabilityContext, data: CloneInput) -> SchemaOut:
    copy = representation.clone_schema(ctx.connection, project_id=ctx.project_id, key=data.key,
                                       version=data.version, name=data.name, by=ctx.actor.id, at=utc_now())
    ctx.record_version(SCHEMA, copy.id, copy.version, copy.content(), f'Clonado de {copy.cloned_from}')
    return _out(ctx, copy)


class UpdateInput(_Input):
    key: str = Field(..., max_length=128)
    name: str | None = Field(None, max_length=255)
    description: str | None = None
    fields: list[FieldIn] | None = None
    capture_layout: dict | None = None


class UpdateOutput(BaseModel):
    field_schema: SchemaOut
    new_version: bool = Field(description='True si el cambio creó una versión nueva (la anterior estaba en uso)')
    removed: list[str]
    retyped: list[dict]
    records_on_previous: int


def _update(ctx: CapabilityContext, data: UpdateInput) -> dict:
    changes = {}
    if 'capture_layout' in data.model_fields_set:
        changes['capture_layout'] = data.capture_layout
    edit = representation.update_schema(
        ctx.connection, lambda s: _records(ctx, s) > 0, project_id=ctx.project_id, key=data.key, by=ctx.actor.id,
        at=utc_now(), name=data.name, description=data.description, fields=_fields(data.fields), **changes)
    kept = edit.schema
    if edit.superseded is not None:
        ctx.record_version(SCHEMA, kept.id, kept.version, kept.content(), 'Versión nueva (la anterior está en uso)')
    else:
        ctx.touch(SCHEMA, kept.id, kept.version)
    previous = edit.superseded
    return {'field_schema': _out(ctx, kept), 'new_version': previous is not None, **edit.impact,
            'records_on_previous': _records(ctx, previous) if previous else 0}


def _archive(ctx: CapabilityContext, data: SchemaRef) -> SchemaOut:
    archived = representation.archive_schema(ctx.connection, project_id=ctx.project_id, key=data.key,
                                             by=ctx.actor.id, at=utc_now())
    ctx.touch(SCHEMA, archived.id, archived.version)
    return _out(ctx, archived)


CAPABILITIES = [
    Capability('representation.schemas.list', 'Lista los esquemas que ve el proyecto (globales y propios), en su '
               'versión más reciente.', EffectClass.READ, ListInput, ListOutput, _list),
    Capability('representation.schemas.get', 'Devuelve un esquema (una versión) y la lista de sus versiones.',
               EffectClass.READ, SchemaRef, GetOutput, _get),
    Capability('representation.schemas.create', 'Crea un esquema con sus campos y su disposición de captura.',
               EffectClass.WRITE, CreateInput, SchemaOut, _create),
    Capability('representation.schemas.clone', 'Crea un esquema nuevo a partir de otro (p. ej. de uno incorporado).',
               EffectClass.WRITE, CloneInput, SchemaOut, _clone),
    Capability('representation.schemas.update', 'Cambia un esquema: en el sitio si nadie usa su versión actual; si '
               'no, crea la versión siguiente. Informa los campos quitados o con otro tipo.', EffectClass.WRITE,
               UpdateInput, UpdateOutput, _update),
    Capability('representation.schemas.archive', 'Archiva un esquema: deja de ofrecerse para registros nuevos.',
               EffectClass.DESTRUCTIVE, SchemaRef, SchemaOut, _archive),
]
