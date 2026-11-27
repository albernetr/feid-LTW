"""Governance tables, registered on the common MetaData."""
from sqlalchemy import Column, Index, Table

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Key, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.audit import AuditOutcome

_OUTCOMES = [o.value for o in AuditOutcome]

AUDIT_EVENTS = Table(
    'audit_events', METADATA,
    Column('id', UUID, primary_key=True),
    Column('occurred_at', UtcTimestamp, nullable=False),
    Column('actor_id', UUID, nullable=False),
    Column('capability_id', Key, nullable=False),
    Column('project_id', UUID),
    Column('artifact_type', Key),
    Column('artifact_id', UUID),
    Column('artifact_version', Number),
    Column('outcome', enum_column_type(_OUTCOMES), nullable=False),
    Column('correlation_id', UUID, nullable=False),
    Column('details', Json, nullable=False),
    enum_check('outcome', _OUTCOMES),
    *json_checks('details', nullable=False),
    Index(None, 'occurred_at'),
    Index(None, 'artifact_type', 'artifact_id'),
    Index(None, 'project_id', 'occurred_at'),
)
