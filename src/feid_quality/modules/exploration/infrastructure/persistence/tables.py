"""Exploration tables (data-model.md: exploration_sessions, exploration_records)."""
from sqlalchemy import Boolean, Column, ForeignKey, Index, Table, Unicode, UnicodeText

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.session import SessionKind, SessionScope, SessionStatus


def _values(enum_type) -> list[str]:
    return [v.value for v in enum_type]


SCOPES, KINDS, STATUSES = _values(SessionScope), _values(SessionKind), _values(SessionStatus)

EXPLORATION_SESSIONS = Table(
    'exploration_sessions', METADATA,
    Column('id', UUID, primary_key=True),
    Column('scope', enum_column_type(SCOPES), nullable=False, server_default='USER'),
    Column('owner_id', UUID, nullable=False),          # an actor id; actors are not a table yet
    Column('project_id', UUID, ForeignKey('projects.id')),
    Column('kind', enum_column_type(KINDS), nullable=False),
    Column('title', Unicode(255), nullable=False, server_default=''),
    Column('environment_id', UUID),                   # `environments` still lives in the v1
    Column('test_item_id', UUID),
    Column('status', enum_column_type(STATUSES), nullable=False, server_default='OPEN'),
    Column('started_at', UtcTimestamp, nullable=False),
    Column('last_activity_at', UtcTimestamp),
    Column('attributes', Json, nullable=False, server_default='{}'),
    enum_check('scope', SCOPES),
    enum_check('kind', KINDS),
    enum_check('status', STATUSES),
    *json_checks('attributes', nullable=False),
    Index(None, 'owner_id', 'project_id', 'kind'),
    Index(None, 'project_id'),
)

EXPLORATION_RECORDS = Table(
    'exploration_records', METADATA,
    Column('id', UUID, primary_key=True),
    Column('session_id', UUID, ForeignKey('exploration_sessions.id', ondelete='CASCADE'), nullable=False),
    Column('position', Number, nullable=False),
    Column('occurred_at', UtcTimestamp, nullable=False),
    Column('request', Json, nullable=False),
    Column('response', Json, nullable=False, server_default='{}'),
    Column('summary', Json, nullable=False, server_default='{}'),
    Column('starred', Boolean, nullable=False, server_default='0'),
    Column('note', UnicodeText, nullable=False, server_default=''),
    *json_checks('request', nullable=False),
    *json_checks('response', nullable=False),
    *json_checks('summary', nullable=False),
    Index(None, 'session_id', 'occurred_at'),
)
