"""Projects tables, registered on the common MetaData."""
from sqlalchemy import Column, ForeignKey, Table, Unicode

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Key, LongText, Name, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.codes import CODED_TYPES
from ...domain.project import STATUSES

_STATUSES = [s.value for s in STATUSES]
_CODED = [t.value for t in CODED_TYPES]

PROJECTS = Table(
    'projects', METADATA,
    Column('id', UUID, primary_key=True),
    Column('name', Name, nullable=False),
    Column('name_key', Name, nullable=False, unique=True),   # case-insensitive uniqueness, same on every dialect
    Column('description', LongText, nullable=False, default=''),
    Column('lifecycle_status', enum_column_type(_STATUSES), nullable=False),
    Column('settings', Json, nullable=False),
    Column('version', Number, nullable=False),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('lifecycle_status', _STATUSES),
    *json_checks('settings', nullable=False),
)

ARTIFACT_CODE_COUNTERS = Table(
    'artifact_code_counters', METADATA,
    Column('project_id', UUID, ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
    Column('artifact_type', Key, primary_key=True),
    Column('prefix', Unicode(10), nullable=False),
    Column('next_value', Number, nullable=False),
    enum_check('artifact_type', _CODED),
)


# Records moved from the v1 as they were (shared_kernel/records.py)
from feid_quality.platform.persistence.records import record_table  # noqa: E402

FEATURES = record_table('features')
SEQUENCES = record_table('sequences')
