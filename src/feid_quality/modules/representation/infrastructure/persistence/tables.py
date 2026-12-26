"""Representation tables, registered on the common MetaData."""
from sqlalchemy import Column, Index, Table

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Flag, Json, Key, LongText, Name, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.document import DocumentStatus, DocumentTarget
from ...domain.schema import SCHEMA_TYPES, SchemaStatus

_STATUSES = [s.value for s in SchemaStatus]
_TYPES = [t.value for t in SCHEMA_TYPES]

FIELD_SCHEMAS = Table(
    'field_schemas', METADATA,
    Column('id', UUID, primary_key=True),          # one row per version
    Column('project_id', UUID),                    # empty: global library
    Column('artifact_type', enum_column_type(_TYPES), nullable=False),
    Column('key', Key, nullable=False),
    Column('version', Number, nullable=False),
    Column('name', Name, nullable=False),
    Column('description', LongText, nullable=False),
    Column('status', enum_column_type(_STATUSES), nullable=False),
    Column('is_builtin', Flag, nullable=False),
    Column('cloned_from', Key),
    Column('definition', Json, nullable=False),
    Column('capture_layout', Json),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('artifact_type', _TYPES),
    enum_check('status', _STATUSES),
    *json_checks('definition', nullable=False),
    *json_checks('capture_layout'),
    # (key, version) is unique among the schemas a project sees; checked by the use case, because a global
    # schema has no project and NULLs do not take part in UNIQUE the same way on every dialect.
    Index(None, 'key', 'version'),
    Index(None, 'project_id', 'artifact_type'),
)

_DOC_STATUSES = [s.value for s in DocumentStatus]
_TARGETS = [t.value for t in DocumentTarget]

DOCUMENT_TEMPLATES = Table(
    'document_templates', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID),                    # empty: global library
    Column('key', Key, nullable=False),            # unique among the documents a project sees (use case)
    Column('name', Name, nullable=False),
    Column('description', LongText, nullable=False),
    Column('target', enum_column_type(_TARGETS), nullable=False),
    Column('status', enum_column_type(_DOC_STATUSES), nullable=False),
    Column('is_builtin', Flag, nullable=False),
    Column('cloned_from', Key),
    Column('header', Json),
    Column('body', Json, nullable=False),
    Column('footer', Json),
    Column('schema_refs', Json, nullable=False),
    Column('version', Number, nullable=False),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('target', _TARGETS),
    enum_check('status', _DOC_STATUSES),
    *json_checks('header'),
    *json_checks('body', nullable=False),
    *json_checks('footer'),
    *json_checks('schema_refs', nullable=False),
    Index(None, 'key'),
    Index(None, 'project_id', 'target'),
)
