"""Public facade of `representation`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from sqlalchemy import Connection

from feid_quality.shared_kernel.artifacts import ArtifactType

from .application import schemas as _schemas
from .application.schemas import Edit, InUse
from .domain import builtins
from .domain.fields import AttributeType, FieldDefinition
from .domain.schema import FieldSchema, SchemaStatus
from .infrastructure.persistence.schema_repository import SqlSchemaRepository

DEFAULT_REQUIREMENT_SCHEMA = builtins.DEFAULT_REQUIREMENT_SCHEMA
BASE_FIELDS = builtins.BASE_FIELDS     # the requirement base, in every requirement schema
STORY_FIELDS = builtins.STORY_FIELDS   # Como / Quiero / Para

__all__ = [
    'AttributeType', 'FieldDefinition', 'FieldSchema', 'SchemaStatus', 'Edit', 'InUse', 'DEFAULT_REQUIREMENT_SCHEMA',
    'BASE_FIELDS', 'STORY_FIELDS',
    'ensure_builtin_schemas', 'resolve_schema', 'get_schema', 'schema_versions', 'list_schemas', 'create_schema',
    'clone_schema', 'update_schema', 'archive_schema',
]


def ensure_builtin_schemas(connection: Connection) -> int:
    return _schemas.ensure_builtins(SqlSchemaRepository(connection))


def resolve_schema(connection: Connection, project_id: str | None, key: str, version: int | None = None) -> FieldSchema:
    """The schema a record is validated with; InvalidValue when it does not exist for the project."""
    return _schemas.resolve(SqlSchemaRepository(connection), project_id, key, version)


def get_schema(connection: Connection, project_id: str | None, key: str, version: int | None = None) -> FieldSchema:
    return _schemas.get(SqlSchemaRepository(connection), project_id, key, version)


def schema_versions(connection: Connection, project_id: str | None, key: str) -> list[FieldSchema]:
    return SqlSchemaRepository(connection).versions(project_id, key)


def list_schemas(connection: Connection, project_id: str | None,
                 artifact_type: ArtifactType | None = None) -> list[FieldSchema]:
    return SqlSchemaRepository(connection).latest(project_id, artifact_type)


def create_schema(connection: Connection, **fields) -> FieldSchema:
    return _schemas.create(SqlSchemaRepository(connection), **fields)


def clone_schema(connection: Connection, **fields) -> FieldSchema:
    return _schemas.clone(SqlSchemaRepository(connection), **fields)


def update_schema(connection: Connection, in_use: InUse, **fields) -> Edit:
    return _schemas.update(SqlSchemaRepository(connection), in_use, **fields)


def archive_schema(connection: Connection, **fields) -> FieldSchema:
    return _schemas.archive(SqlSchemaRepository(connection), **fields)
