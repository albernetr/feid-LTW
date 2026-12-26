"""Exploration tables (data-model.md: exploration_sessions, exploration_records)."""
from sqlalchemy import Boolean, Column, ForeignKey, Index, Table, Unicode, UnicodeText

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Name, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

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
    Column('environment_id', UUID),                   # it may be deleted later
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

# Collections (E6.2b-2f): what someone keeps to have it at hand, without it being a test (data-model.md)
EXPLORATION_COLLECTIONS = Table(
    'exploration_collections', METADATA,
    Column('id', UUID, primary_key=True),
    Column('scope', enum_column_type(SCOPES), nullable=False, server_default='USER'),
    Column('owner_id', UUID, nullable=False),          # an actor id; actors are not a table yet
    Column('project_id', UUID, ForeignKey('projects.id')),
    Column('title', Unicode(255), nullable=False),
    Column('description', UnicodeText, nullable=False, server_default=''),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    Column('attributes', Json, nullable=False, server_default='{}'),
    enum_check('scope', SCOPES),
    *json_checks('attributes', nullable=False),
    Index(None, 'project_id', 'scope'),
    Index(None, 'owner_id'),
)

EXPLORATION_COLLECTION_ITEMS = Table(
    'exploration_collection_items', METADATA,
    Column('id', UUID, primary_key=True),
    Column('collection_id', UUID, ForeignKey('exploration_collections.id', ondelete='CASCADE'), nullable=False),
    Column('position', Number, nullable=False),
    Column('kind', enum_column_type(KINDS), nullable=False),
    Column('title', Unicode(255), nullable=False),
    Column('request', Json, nullable=False),
    Column('response', Json, nullable=False, server_default='{}'),
    Column('summary', Json, nullable=False, server_default='{}'),
    Column('note', UnicodeText, nullable=False, server_default=''),
    Column('source_record_id', UUID),                 # a history record; it may be discarded later
    Column('converted_to', UUID),                     # a test_implementations id; it may be deleted later
    Column('folder', Unicode(1000), nullable=False, server_default=''),   # 'A / B' (WB-10)
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('kind', KINDS),
    *json_checks('request', nullable=False),
    *json_checks('response', nullable=False),
    *json_checks('summary', nullable=False),
    Index(None, 'collection_id', 'position'),
)


# --------------------------------------------------------------------------- the Observador (CR-16)

TAPS = Table(
    'taps', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('name', Name, nullable=False),
    Column('company', Name, nullable=False, server_default=''),
    Column('owner', Name, nullable=False, server_default=''),
    Column('listen_port', Number, nullable=False, unique=True),
    Column('target', Unicode(2000), nullable=False),
    Column('test_item_id', UUID),                     # a component; it may be deleted later
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    Index(None, 'project_id'),
)

MOCKS = Table(
    'mocks', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('name', Name, nullable=False),
    Column('listen_port', Number, nullable=False, unique=True),
    Column('test_item_id', UUID, nullable=False),     # the component whose contract it answers; it may be deleted later
    Column('delay_ms', Number, nullable=False, server_default='0'),
    Column('rules', Json, nullable=False, server_default='[]'),   # its scenarios
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    *json_checks('rules', nullable=False),
    Index(None, 'project_id'),
)

OBSERVED_INTERFACES = Table(
    'observed_interfaces', METADATA,
    Column('id', Unicode(64), primary_key=True),      # a hash of who it is
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('module', Name, nullable=False),
    Column('method', Unicode(10), nullable=False),
    Column('path_template', UnicodeText, nullable=False),
    Column('origin', Unicode(2000)),
    Column('learnt', Json, nullable=False, server_default='{}'),
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    *json_checks('learnt', nullable=False),
    Index(None, 'project_id'),
)

# The executions the Observador already learnt from: each one counts once.
OBSERVED_EXECUTIONS = Table(
    'observed_executions', METADATA,
    Column('execution_id', UUID, primary_key=True),   # it may be purged later
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Index(None, 'project_id'),
)


# --------------------------------------------------------------------------- the map of a bot's paths (CR-29)

CONVERSATION_EXPLORATIONS = Table(
    'conversation_explorations', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('implementation_id', UUID, nullable=False, unique=True),     # the saved conversation
    Column('instructions', UnicodeText, nullable=False, server_default=''),
    Column('data_goals', Json, nullable=False, server_default='[]'),
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    *json_checks('data_goals', nullable=False),
    Index(None, 'project_id'),
)

CONVERSATION_NODES = Table(
    'conversation_nodes', METADATA,
    Column('id', UUID, primary_key=True),
    Column('exploration_id', UUID, ForeignKey('conversation_explorations.id', ondelete='CASCADE'), nullable=False),
    Column('parent_id', UUID),                        # another node of the same map
    Column('position', Number, nullable=False),
    Column('message', UnicodeText, nullable=False),
    Column('chosen_option', UnicodeText),
    Column('bot_reply', UnicodeText, nullable=False, server_default=''),
    Column('options_offered', Json, nullable=False, server_default='[]'),
    Column('workflow_id', UUID),                      # a flow; it may be deleted later
    *json_checks('options_offered', nullable=False),
    Index(None, 'exploration_id'),
)
