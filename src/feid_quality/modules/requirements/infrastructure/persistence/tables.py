"""Requirements tables, registered on the common MetaData."""
from sqlalchemy import Column, ForeignKey, Index, Table, Unicode

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Key, LongText, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)
from feid_quality.shared_kernel.artifacts import LifecycleStatus, Priority

from ...domain.requirement import CriterionFormat, RequirementType

_STATUSES = [s.value for s in LifecycleStatus]
_PRIORITIES = [p.value for p in Priority]
_TYPES = [t.value for t in RequirementType]
_FORMATS = [f.value for f in CriterionFormat]

REQUIREMENTS = Table(
    'requirements', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    # Assigned by the server and never changed; empty while the project has no prefix (as in the v1). Its
    # uniqueness per project is checked by the use case, because SQL Server treats NULLs as equal in UNIQUE.
    Column('code', Unicode(32)),
    Column('title', Unicode(250), nullable=False),
    Column('description', LongText, nullable=False),
    Column('lifecycle_status', enum_column_type(_STATUSES), nullable=False),
    Column('version', Number, nullable=False),
    Column('requirement_type', enum_column_type(_TYPES), nullable=False),
    Column('priority', enum_column_type(_PRIORITIES), nullable=False),
    Column('parent_id', UUID, ForeignKey('requirements.id')),
    Column('level', Key),
    Column('feature_id', UUID),            # `features` still lives in the v1: no foreign key until it moves
    Column('schema_ref', Key, nullable=False),
    Column('schema_version', Number, nullable=False),
    Column('attributes', Json, nullable=False),
    Column('tags', Json, nullable=False),
    Column('external_refs', Json, nullable=False),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('lifecycle_status', _STATUSES),
    enum_check('requirement_type', _TYPES),
    enum_check('priority', _PRIORITIES),
    *json_checks('attributes', nullable=False),
    *json_checks('tags', nullable=False),
    *json_checks('external_refs', nullable=False),
    Index(None, 'project_id', 'created_at'),
    Index(None, 'project_id', 'code'),
)

ACCEPTANCE_CRITERIA = Table(
    'acceptance_criteria', METADATA,
    Column('id', UUID, primary_key=True),
    Column('requirement_id', UUID, ForeignKey('requirements.id', ondelete='CASCADE'), nullable=False),
    Column('code', Unicode(32)),
    Column('position', Number, nullable=False),
    Column('text', LongText, nullable=False),
    Column('format', enum_column_type(_FORMATS), nullable=False),
    Column('attributes', Json, nullable=False),
    enum_check('format', _FORMATS),
    *json_checks('attributes', nullable=False),
    Index(None, 'requirement_id', 'position'),
)
