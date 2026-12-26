"""Schema catalog use cases. Whether a version is in use is asked from outside (the capability asks the
modules that capture records with it), so `representation` depends on no other module."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from typing import Callable, Protocol

from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.errors import Conflict, InvalidValue, NotFound, PreconditionFailed

from ..domain import builtins
from ..domain.fields import FieldDefinition
from ..domain.schema import FieldSchema, SchemaStatus, impact, slug

InUse = Callable[[FieldSchema], bool]


class SchemaRepository(Protocol):
    def get(self, schema_id: str) -> FieldSchema | None: ...
    def version(self, project_id: str | None, key: str, version: int | None = None) -> FieldSchema | None: ...
    def versions(self, project_id: str | None, key: str) -> list[FieldSchema]: ...
    def latest(self, project_id: str | None, artifact_type: ArtifactType | None = None) -> list[FieldSchema]: ...
    def key_taken(self, key: str) -> bool: ...
    def add(self, schema: FieldSchema) -> None: ...
    def update(self, schema: FieldSchema) -> None: ...


def ensure_builtins(repository: SchemaRepository) -> int:
    """Seeds the built-in schemas (idempotent). They are owned by the code: a stored copy that differs from its
    definition is brought back to it. Returns how many were added or refreshed."""
    changed = 0
    for schema in builtins.BUILTINS:
        stored = repository.get(schema.id)
        if stored is None:
            repository.add(schema)
            changed += 1
        elif stored.content() != schema.content() or stored.status is not schema.status:
            repository.update(schema)
            changed += 1
    return changed


def resolve(repository: SchemaRepository, project_id: str | None, key: str, version: int | None = None) -> FieldSchema:
    schema = repository.version(project_id, key, version)
    if schema is None:
        raise InvalidValue(f'Esquema desconocido: {key}' + (f'@{version}' if version else ''))
    return schema


def fields_from(data: list[dict], previous: tuple[FieldDefinition, ...] = ()) -> tuple[FieldDefinition, ...]:
    """Field definitions from input; a field without an id keeps the id its key already had, or gets a new one."""
    known = {f.key: f.field_id for f in previous}

    def build(item: dict) -> FieldDefinition:
        item = dict(item)
        item.setdefault('field_id', known.get(item.get('key')) or str(uuid.uuid4()))
        if item.get('properties') is not None:
            item['properties'] = [dict(p, field_id=p.get('field_id') or str(uuid.uuid4())) for p in item['properties']]
        return FieldDefinition.from_dict(item)
    return tuple(build(item) for item in data)


def _free_key(repository: SchemaRepository, wanted: str) -> str:
    key, n = slug(wanted), 1
    while repository.key_taken(key):
        n += 1
        key = f'{slug(wanted)[:60]}_{n}'
    return key


def create(repository: SchemaRepository, *, project_id: str | None, artifact_type: ArtifactType, name: str,
           fields: list[dict], by: str, at: dt.datetime, key: str | None = None, description: str = '',
           capture_layout: dict | None = None) -> FieldSchema:
    if key and repository.key_taken(key):
        raise Conflict(f'Ya existe un esquema con la clave «{key}»')
    schema = FieldSchema(id=str(uuid.uuid4()), key=key or _free_key(repository, name), version=1, name=name.strip(),
                         artifact_type=artifact_type, status=SchemaStatus.ACTIVE, fields=fields_from(fields),
                         created_by=by, created_at=at, updated_by=by, updated_at=at, project_id=project_id,
                         description=(description or '').strip(), capture_layout=capture_layout)
    repository.add(schema)
    return schema


def clone(repository: SchemaRepository, *, project_id: str | None, key: str, version: int | None, name: str | None,
          by: str, at: dt.datetime) -> FieldSchema:
    """A new schema (version 1) with the fields and layout of another; field ids are kept, so values captured with
    the original read the same under the copy."""
    source = resolve(repository, project_id, key, version)
    name = (name or f'{source.name} (copia)').strip()
    copy = dataclasses.replace(source, id=str(uuid.uuid4()), key=_free_key(repository, name), version=1, name=name,
                               status=SchemaStatus.ACTIVE, is_builtin=False, cloned_from=source.ref,
                               project_id=project_id, created_by=by, created_at=at, updated_by=by, updated_at=at)
    repository.add(copy)
    return copy


@dataclasses.dataclass(frozen=True)
class Edit:
    schema: FieldSchema           # the version that stays current
    superseded: FieldSchema | None
    impact: dict                  # fields removed or retyped by this edit


def update(repository: SchemaRepository, in_use: InUse, *, project_id: str | None, key: str, by: str,
           at: dt.datetime, name: str | None = None, description: str | None = None,
           fields: list[dict] | None = None, capture_layout=dataclasses.MISSING) -> Edit:
    current = resolve(repository, project_id, key)
    if current.project_id != project_id:
        raise PreconditionFailed('Este esquema es de otro alcance: clónalo para adaptarlo aquí')
    changes = {}
    if name is not None:
        changes['name'] = name.strip()
    if description is not None:
        changes['description'] = description.strip()
    if fields is not None:
        changes['fields'] = fields_from(fields, current.fields)
    if capture_layout is not dataclasses.MISSING:
        changes['capture_layout'] = capture_layout
    kept, superseded = current.edited(by=by, at=at, in_use=in_use(current), new_id=str(uuid.uuid4()), **changes)
    if superseded is not None:
        repository.update(superseded)
        repository.add(kept)
    elif kept is not current:
        repository.update(kept)
    return Edit(kept, superseded, impact(current.fields, kept.fields))


def archive(repository: SchemaRepository, *, project_id: str | None, key: str, by: str, at: dt.datetime) -> FieldSchema:
    current = resolve(repository, project_id, key)
    if current.is_builtin:
        raise PreconditionFailed('Los esquemas incorporados no se archivan')
    if current.project_id != project_id:
        raise PreconditionFailed('Este esquema es de otro alcance')
    archived = dataclasses.replace(current, status=SchemaStatus.ARCHIVED, updated_by=by, updated_at=at)
    repository.update(archived)
    return archived


def own_versions(repository: SchemaRepository, project_id: str | None) -> list[FieldSchema]:
    """Every version of the schemas of that scope (the project's, or the global library's), none built in."""
    return [version for latest in repository.latest(project_id)
            if not latest.is_builtin and latest.project_id == project_id
            for version in repository.versions(project_id, latest.key) if version.project_id == project_id]


def put(repository: SchemaRepository, schema: FieldSchema) -> FieldSchema:
    """A version that comes from another installation (a package) and is not here. A key another scope already has
    gets a suffix."""
    others = [s for s in repository.versions(schema.project_id, schema.key) if s.project_id != schema.project_id]
    schema = dataclasses.replace(schema, key=_free_key(repository, schema.key) if others else schema.key,
                                 is_builtin=False)
    repository.add(schema)
    return schema


def get(repository: SchemaRepository, project_id: str | None, key: str, version: int | None = None) -> FieldSchema:
    schema = repository.version(project_id, key, version)
    if schema is None:
        raise NotFound('Esquema inexistente', key=key)
    return schema
