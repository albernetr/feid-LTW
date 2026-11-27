"""`FieldSchema`: a versioned format of an artifact type: its own fields plus how the capture form is laid out
(Q-013 and Q-014, 2026-11-27). The core fields of the artifact (title, priority, criteria…) are not declared
here: they belong to the artifact itself; the layout may still place them, by key.

Versions (2026-11-27, option A): while no record uses the current version it is edited in place; once one does,
saving creates the next version. Records keep the version they were captured with; new ones use the latest."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import re
import unicodedata

from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

from .fields import FieldDefinition, _unique_keys, clean_record

SCHEMA_KEY = re.compile(r'^[a-z][a-z0-9_]{0,63}$')
SCHEMA_TYPES = (ArtifactType.REQUIREMENT, ArtifactType.TEST_SPECIFICATION, ArtifactType.DEFECT)


class SchemaStatus(str, enum.Enum):
    ACTIVE = 'ACTIVE'          # the latest version of a schema that can be chosen
    SUPERSEDED = 'SUPERSEDED'  # an older version, kept for the records captured with it
    ARCHIVED = 'ARCHIVED'      # no longer offered for new records


def slug(text: str) -> str:
    plain = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode('ascii')   # «é» -> «e»
    key = re.sub(r'[^a-z0-9]+', '_', plain.strip().lower()).strip('_')
    if not key or not key[0].isalpha():
        key = f'schema_{key}'.strip('_')
    return key[:64]


@dataclasses.dataclass(frozen=True)
class FieldSchema:
    id: str
    key: str
    version: int
    name: str
    artifact_type: ArtifactType
    status: SchemaStatus
    fields: tuple[FieldDefinition, ...]
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    project_id: str | None = None          # None: global library
    description: str = ''
    is_builtin: bool = False
    cloned_from: str | None = None         # 'key@version' it was copied from
    capture_layout: dict | None = None     # serialized Region tree (header/body/footer), optional

    def __post_init__(self) -> None:
        if not SCHEMA_KEY.match(self.key or ''):
            raise InvalidValue(f'Clave de esquema inválida: «{self.key}»')
        if not (self.name or '').strip():
            raise InvalidValue('El esquema necesita un nombre')
        if self.artifact_type not in SCHEMA_TYPES:
            raise InvalidValue('Ese tipo de artefacto no admite esquemas')
        _unique_keys(self.fields, f'el esquema «{self.name}»')

    @property
    def ref(self) -> str:
        return f'{self.key}@{self.version}'

    def clean(self, attributes: dict | None) -> dict:
        return clean_record(self.fields, attributes)

    def content(self) -> dict:
        """What a change compares: never who or when."""
        return {'name': self.name, 'description': self.description,
                'fields': [f.to_dict() for f in self.fields], 'capture_layout': self.capture_layout}

    def edited(self, *, by: str, at: dt.datetime, in_use: bool, new_id: str, **changes) -> tuple['FieldSchema', 'FieldSchema | None']:
        """(the version to keep, the previous one to supersede or None). Built-in schemas are not edited: clone them."""
        if self.is_builtin:
            raise PreconditionFailed('Los esquemas incorporados no se editan: clónalo para adaptarlo')
        if self.status is SchemaStatus.ARCHIVED:
            raise PreconditionFailed('El esquema está archivado')
        updated = dataclasses.replace(self, **changes)
        if updated.content() == self.content():
            return self, None
        _keep_field_ids(self.fields, updated.fields)
        if not in_use:
            return dataclasses.replace(updated, updated_by=by, updated_at=at), None
        following = dataclasses.replace(updated, id=new_id, version=self.version + 1, created_by=by, created_at=at,
                                        updated_by=by, updated_at=at, status=SchemaStatus.ACTIVE)
        return following, dataclasses.replace(self, status=SchemaStatus.SUPERSEDED)


def _keep_field_ids(before, after) -> None:
    """A field keeps its id across versions; a reused key with another id would make two fields look like one."""
    previous = {f.key: f.field_id for f in before}
    for field in after:
        if field.key in previous and previous[field.key] != field.field_id:
            raise InvalidValue(f'El campo «{field.key}» ya existía con otro identificador')


def impact(before: tuple[FieldDefinition, ...], after: tuple[FieldDefinition, ...]) -> dict:
    """Fields removed or retyped by an edit (renaming a key counts as removed + new)."""
    now = {f.key: f for f in after}
    removed = [f.key for f in before if f.key not in now]
    retyped = [{'key': f.key, 'from': f.type.value, 'to': now[f.key].type.value}
               for f in before if f.key in now and now[f.key].type is not f.type]
    return {'removed': removed, 'retyped': retyped}
