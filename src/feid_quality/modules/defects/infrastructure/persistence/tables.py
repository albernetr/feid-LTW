"""Defect tables (data-model.md: defects), registered on the common MetaData."""
from sqlalchemy import Column, ForeignKey, Index, Table, Unicode

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Key, LongText, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)
from feid_quality.shared_kernel.artifacts import Priority

from ...domain.defect import DefectStatus, DetectionKind, Severity

_STATUSES = [s.value for s in DefectStatus]
_SEVERITIES = [s.value for s in Severity]
_PRIORITIES = [p.value for p in Priority]
_KINDS = [k.value for k in DetectionKind]

DEFECTS = Table(
    'defects', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('code', Unicode(32)),            # unique per project, assigned by the use case
    Column('title', Unicode(250), nullable=False),
    Column('description', LongText, nullable=False),
    Column('status', enum_column_type(_STATUSES), nullable=False, server_default='DETECTED'),
    Column('status_note', LongText, nullable=False),
    Column('severity', enum_column_type(_SEVERITIES), nullable=False, server_default='MEDIUM'),
    Column('priority', enum_column_type(_PRIORITIES), nullable=False, server_default='MEDIUM'),
    Column('version', Number, nullable=False),
    Column('failure_brief', Json, nullable=False),          # the ltw.failure/1 brief, frozen when it was reported
    Column('detection_kind', enum_column_type(_KINDS), nullable=False, server_default='MANUAL'),
    Column('detected_in_execution_id', UUID),               # test_executions (not a FK: history can be pruned)
    Column('detected_in_record_id', UUID),                  # exploration_records (they are discarded over time)
    Column('detected_by_implementation_id', UUID),          # the test that detected it: what verifying runs again
    Column('detected_in_workflow_id', UUID),
    Column('detected_environment_id', UUID),                # `environments` still lives in the v1
    Column('detected_at', UtcTimestamp),
    Column('duplicate_of_id', UUID, ForeignKey('defects.id')),
    Column('verifications', Json, nullable=False),
    Column('schema_ref', Key, nullable=False),
    Column('schema_version', Number, nullable=False),
    Column('attributes', Json, nullable=False),
    Column('tags', Json, nullable=False),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('status', _STATUSES),
    enum_check('severity', _SEVERITIES),
    enum_check('priority', _PRIORITIES),
    enum_check('detection_kind', _KINDS),
    *json_checks('failure_brief', nullable=False),
    *json_checks('verifications', nullable=False),
    *json_checks('attributes', nullable=False),
    *json_checks('tags', nullable=False),
    Index(None, 'project_id', 'status'),
    Index(None, 'project_id', 'code'),
    Index(None, 'detected_by_implementation_id'),
)
