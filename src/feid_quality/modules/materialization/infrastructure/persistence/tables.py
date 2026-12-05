"""Materialization tables, registered on the common MetaData."""
from sqlalchemy import Column, Float, ForeignKey, Index, Table, Unicode

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.implementation import StepKind

_KINDS = [k.value for k in StepKind]

TEST_IMPLEMENTATIONS = Table(
    'test_implementations', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('title', Unicode(250), nullable=False, server_default=''),
    Column('specification_id', UUID, ForeignKey('test_specifications.id')),   # none: it stands on its own
    Column('specification_version', Number),
    Column('version', Number, nullable=False),
    Column('environment_id', UUID),        # it may be deleted later
    Column('tags', Json, nullable=False, server_default='[]'),
    Column('settings', Json, nullable=False, server_default='{}'),
    Column('attributes', Json, nullable=False, server_default='{}'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    *json_checks('tags', nullable=False),
    *json_checks('settings', nullable=False),
    *json_checks('attributes', nullable=False),
    Index(None, 'specification_id'),
    Index(None, 'project_id'),
)

IMPLEMENTATION_STEPS = Table(
    'implementation_steps', METADATA,
    Column('id', UUID, primary_key=True),
    Column('implementation_id', UUID, ForeignKey('test_implementations.id', ondelete='CASCADE'), nullable=False),
    Column('position', Number, nullable=False),
    Column('test_step_id', UUID),   # the TestStep it carries out, if any (test_design owns it)
    Column('kind', enum_column_type(_KINDS), nullable=False),
    Column('technical', Json, nullable=False),
    enum_check('kind', _KINDS),
    *json_checks('technical', nullable=False),
    Index(None, 'implementation_id', 'position'),
)

# --------------------------------------------------------------------------- workflows (E6.3c-1)
from ...domain.workflow import FailurePolicy  # noqa: E402

_POLICIES = [p.value for p in FailurePolicy]

TEST_WORKFLOWS = Table(
    'test_workflows', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('title', Unicode(250), nullable=False),
    Column('version', Number, nullable=False),
    Column('environment_id', UUID),
    Column('specification_id', UUID, ForeignKey('test_specifications.id')),
    Column('specification_version', Number),
    Column('on_failure', enum_column_type(_POLICIES), nullable=False, server_default='CONTINUE'),
    Column('retries', Number, nullable=False, server_default='0'),
    Column('retry_delay_s', Float, nullable=False, server_default='0'),
    Column('variables', Json, nullable=False, server_default='{}'),
    Column('seq_start', Number),
    Column('draws', Json, nullable=False, server_default='[]'),
    Column('attributes', Json, nullable=False, server_default='{}'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('on_failure', _POLICIES),
    *json_checks('variables', nullable=False),
    *json_checks('draws', nullable=False),
    *json_checks('attributes', nullable=False),
    Index(None, 'project_id'),
    Index(None, 'specification_id'),
)

WORKFLOW_STEPS = Table(
    'workflow_steps', METADATA,
    Column('id', UUID, primary_key=True),
    Column('workflow_id', UUID, ForeignKey('test_workflows.id', ondelete='CASCADE'), nullable=False),
    Column('position', Number, nullable=False),
    Column('alias', Unicode(64), nullable=False),
    Column('implementation_id', UUID, nullable=False),   # no foreign key: a deleted one is reported when it runs
    Column('environment_id', UUID),
    Column('enrich', Json, nullable=False, server_default='[]'),
    *json_checks('enrich', nullable=False),
    Index(None, 'workflow_id', 'position'),
    Index(None, 'implementation_id'),
)

# --------------------------------------------------------------------------- attachments (WB-5b)
from sqlalchemy import LargeBinary  # noqa: E402

ATTACHMENTS = Table(
    'attachments', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id')),     # none: a draft outside any project
    Column('filename', Unicode(255), nullable=False),
    Column('content_type', Unicode(255), nullable=False),
    Column('size', Number, nullable=False),
    Column('content', LargeBinary, nullable=False),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Index(None, 'project_id'),
)
