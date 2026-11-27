"""Test design tables, registered on the common MetaData."""
from sqlalchemy import Column, ForeignKey, Index, Table, Unicode

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Key, LongText, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)
from feid_quality.shared_kernel.artifacts import LifecycleStatus, Priority

from ...domain.specification import Source, TestType

_STATUSES = [s.value for s in LifecycleStatus]
_PRIORITIES = [p.value for p in Priority]
_TYPES = [t.value for t in TestType]
_SOURCES = [s.value for s in Source]

TEST_SPECIFICATIONS = Table(
    'test_specifications', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('code', Unicode(32)),            # unique per project, checked by the use case (NULLs, SQL Server)
    Column('title', Unicode(250), nullable=False),
    Column('preconditions', LongText, nullable=False),
    Column('lifecycle_status', enum_column_type(_STATUSES), nullable=False),
    Column('version', Number, nullable=False),
    Column('priority', enum_column_type(_PRIORITIES), nullable=False),
    Column('test_type', enum_column_type(_TYPES), nullable=False),
    Column('feature_id', UUID),             # `features` still lives in the v1: no foreign key until it moves
    Column('schema_ref', Key, nullable=False),
    Column('schema_version', Number, nullable=False),
    Column('attributes', Json, nullable=False),
    Column('tags', Json, nullable=False),
    Column('source', enum_column_type(_SOURCES), nullable=False, server_default='MANUAL'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('lifecycle_status', _STATUSES),
    enum_check('priority', _PRIORITIES),
    enum_check('test_type', _TYPES),
    enum_check('source', _SOURCES),
    *json_checks('attributes', nullable=False),
    *json_checks('tags', nullable=False),
    Index(None, 'project_id', 'created_at'),
    Index(None, 'project_id', 'code'),
)

TEST_STEPS = Table(
    'test_steps', METADATA,
    Column('id', UUID, primary_key=True),
    Column('specification_id', UUID, ForeignKey('test_specifications.id', ondelete='CASCADE'), nullable=False),
    Column('position', Number, nullable=False),
    Column('action', LongText, nullable=False),
    Column('expected', LongText, nullable=False),
    Column('data', Json, nullable=False),
    Column('mapping', Json, nullable=False),
    *json_checks('data', nullable=False),
    *json_checks('mapping', nullable=False),
    Index(None, 'specification_id', 'position'),
)
