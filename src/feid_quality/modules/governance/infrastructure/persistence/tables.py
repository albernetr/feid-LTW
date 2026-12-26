"""Governance tables, registered on the common MetaData."""
from sqlalchemy import Boolean, Column, ForeignKey, Index, Table, Unicode, UniqueConstraint, text

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, ArtifactRef, Json, Key, Name, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.account import SignIn
from ...domain.assistant_thread import ThreadSubject
from ...domain.audit import AuditOutcome
from ...domain.connectivity import ConnectorKind, PolicyScope

_OUTCOMES = [o.value for o in AuditOutcome]

AUDIT_EVENTS = Table(
    'audit_events', METADATA,
    Column('id', UUID, primary_key=True),
    Column('occurred_at', UtcTimestamp, nullable=False),
    Column('actor_id', UUID, nullable=False),
    Column('capability_id', Key, nullable=False),
    Column('project_id', UUID),
    Column('artifact_type', Key),
    Column('artifact_id', ArtifactRef),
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


# Connectors and connectivity policies (data-model.md; E6.4b: issue trackers)
_KINDS = [k.value for k in ConnectorKind]
_SCOPES = [s.value for s in PolicyScope]

CONNECTORS = Table(
    'connectors', METADATA,
    Column('id', UUID, primary_key=True),
    Column('kind', enum_column_type(_KINDS), nullable=False),
    Column('provider', Key, nullable=False),
    Column('name', Unicode(250), nullable=False),
    Column('endpoint', Unicode(500)),                 # a base URL that is not the provider's usual one
    Column('secret_ref', Unicode(64)),                # the NAME of a secret of the system store, never its value
    Column('settings', Json, nullable=False),
    Column('is_local', Boolean, nullable=False, server_default='0'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('kind', _KINDS),
    *json_checks('settings', nullable=False),
    Index(None, 'kind'),
)

CONNECTIVITY_POLICIES = Table(
    'connectivity_policies', METADATA,
    Column('id', UUID, primary_key=True),
    Column('scope', enum_column_type(_SCOPES), nullable=False),
    Column('project_id', UUID, ForeignKey('projects.id')),
    Column('connector_id', UUID, ForeignKey('connectors.id', ondelete='CASCADE'), nullable=False),
    Column('allowed', Boolean, nullable=False),
    Column('data_policy', Json, nullable=False),      # {allowed_data: [...]}: what may leave towards the connector
    Column('settings', Json, nullable=False),         # a project's: defect_destination, target, work_item_type
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('scope', _SCOPES),
    *json_checks('data_policy', nullable=False),
    *json_checks('settings', nullable=False),
    Index(None, 'connector_id', 'scope'),
    Index(None, 'project_id'),
)


# The people who sign in (CR-27)
_SIGN_IN = [s.value for s in SignIn]

USER_ACCOUNTS = Table(
    'user_accounts', METADATA,
    Column('id', UUID, primary_key=True),
    Column('first_name', Unicode(100), nullable=False),
    Column('last_name', Unicode(100), nullable=False),
    Column('email', Name, nullable=False),
    Column('email_key', Name, nullable=False, unique=True),       # case-insensitive uniqueness, same on every dialect
    Column('sign_in', enum_column_type(_SIGN_IN), nullable=False),
    Column('password_hash', Unicode(255)),
    Column('windows_username', Name),
    Column('windows_key', Name),
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('sign_in', _SIGN_IN),
    Index(None, 'windows_key', unique=True, sqlite_where=text('windows_key IS NOT NULL'),
          mssql_where=text('windows_key IS NOT NULL')),
)


# What each person talks about with the AI assistant on an artifact (CR-29)
_SUBJECTS = [s.value for s in ThreadSubject]

ASSISTANT_THREADS = Table(
    'assistant_threads', METADATA,
    Column('id', UUID, primary_key=True),
    Column('owner_id', UUID, nullable=False),         # the person
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('subject_type', enum_column_type(_SUBJECTS), nullable=False),
    Column('subject_id', UUID, nullable=False),
    Column('remembers', Boolean, nullable=False, server_default='1'),
    Column('turns', Json, nullable=False, server_default='[]'),
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('subject_type', _SUBJECTS),
    *json_checks('turns', nullable=False),
    UniqueConstraint('owner_id', 'subject_type', 'subject_id'),
    Index(None, 'project_id'),
    Index(None, 'subject_type', 'subject_id'),
)


# The settings of the installation: each one is a name and its value
SETTINGS = Table(
    'settings', METADATA,
    Column('id', Name, primary_key=True),
    Column('value', Json),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    *json_checks('value'),
)
