"""Execution tables (data-model.md: test_runs, test_executions, step_executions, evaluations, evidence)."""
from sqlalchemy import Boolean, Column, Float, ForeignKey, Index, Table, Unicode, UnicodeText, UniqueConstraint

from feid_quality.platform.persistence.schema import (
    METADATA, UUID, Json, Name, Number, UtcTimestamp, enum_check, enum_column_type, json_checks)

from ...domain.execution import EvaluationKind, EvidenceKind, ExecutionStatus, Outcome, RunTrigger, TargetType


def _values(enum_type) -> list[str]:
    return [v.value for v in enum_type]


TRIGGERS, TARGETS, STATUSES, OUTCOMES = _values(RunTrigger), _values(TargetType), _values(ExecutionStatus), _values(Outcome)
EVALUATION_KINDS, EVIDENCE_KINDS = _values(EvaluationKind), _values(EvidenceKind)

TEST_RUNS = Table(
    'test_runs', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('parent_run_id', UUID, ForeignKey('test_runs.id', ondelete='CASCADE')),   # a flow inside a suite
    Column('trigger', enum_column_type(TRIGGERS), nullable=False),
    Column('requested_by', UUID),
    Column('target_type', enum_column_type(TARGETS), nullable=False),
    Column('target_id', UUID),
    Column('environment_id', UUID),           # `environments` still lives in the v1: no foreign key until it moves
    Column('execution_status', enum_column_type(STATUSES), nullable=False),
    Column('outcome', enum_column_type(OUTCOMES)),
    Column('summary', Json, nullable=False, server_default='{}'),
    Column('attributes', Json, nullable=False, server_default='{}'),
    Column('correlation_id', UUID, nullable=False),
    Column('started_at', UtcTimestamp, nullable=False),
    Column('finished_at', UtcTimestamp),
    Column('duration_ms', Float),
    enum_check('trigger', TRIGGERS),
    enum_check('target_type', TARGETS),
    enum_check('execution_status', STATUSES),
    enum_check('outcome', OUTCOMES),
    *json_checks('summary', nullable=False),
    *json_checks('attributes', nullable=False),
    Index(None, 'project_id', 'started_at'),
    Index(None, 'target_type', 'target_id'),
    Index(None, 'parent_run_id'),
)

TEST_EXECUTIONS = Table(
    'test_executions', METADATA,
    Column('id', UUID, primary_key=True),
    Column('test_run_id', UUID, ForeignKey('test_runs.id', ondelete='CASCADE'), nullable=False),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    # No foreign keys to what was executed: the history outlives an implementation that is later deleted.
    Column('implementation_id', UUID),
    Column('implementation_version', Number),
    Column('specification_id', UUID),
    Column('specification_version', Number),
    Column('environment_id', UUID),
    Column('executed_by', UUID),
    Column('position', Number),
    Column('execution_status', enum_column_type(STATUSES), nullable=False),
    Column('outcome', enum_column_type(OUTCOMES)),
    Column('effective_configuration', Json, nullable=False, server_default='{}'),
    Column('error_message', UnicodeText, nullable=False, server_default=''),
    Column('metrics', Json, nullable=False, server_default='{}'),
    Column('attributes', Json, nullable=False, server_default='{}'),
    Column('started_at', UtcTimestamp, nullable=False),
    Column('finished_at', UtcTimestamp),
    Column('duration_ms', Float),
    enum_check('execution_status', STATUSES),
    enum_check('outcome', OUTCOMES),
    *json_checks('effective_configuration', nullable=False),
    *json_checks('metrics', nullable=False),
    *json_checks('attributes', nullable=False),
    Index(None, 'test_run_id', 'position'),
    Index(None, 'implementation_id', 'started_at'),
    Index(None, 'project_id', 'started_at'),
)

STEP_EXECUTIONS = Table(
    'step_executions', METADATA,
    Column('id', UUID, primary_key=True),
    Column('test_execution_id', UUID, ForeignKey('test_executions.id', ondelete='CASCADE'), nullable=False),
    Column('implementation_step_id', UUID),
    Column('position', Number, nullable=False),
    Column('outcome', enum_column_type(OUTCOMES)),
    Column('request', Json),
    Column('response', Json),
    Column('extracted', Json, nullable=False, server_default='{}'),
    Column('duration_ms', Float),
    Column('attributes', Json, nullable=False, server_default='{}'),
    enum_check('outcome', OUTCOMES),
    *json_checks('request'),
    *json_checks('response'),
    *json_checks('extracted', nullable=False),
    *json_checks('attributes', nullable=False),
    Index(None, 'test_execution_id', 'position'),
)

EVALUATIONS = Table(
    'evaluations', METADATA,
    Column('id', UUID, primary_key=True),
    Column('test_execution_id', UUID, ForeignKey('test_executions.id', ondelete='CASCADE'), nullable=False),
    Column('step_position', Number),
    Column('position', Number, nullable=False),
    Column('kind', enum_column_type(EVALUATION_KINDS), nullable=False),
    Column('rule', Json, nullable=False),
    Column('passed', Boolean, nullable=False),
    Column('actual', Json),
    Column('message', UnicodeText, nullable=False, server_default=''),
    Column('evaluator', Unicode(255)),
    enum_check('kind', EVALUATION_KINDS),
    *json_checks('rule', nullable=False),
    *json_checks('actual'),
    Index(None, 'test_execution_id', 'position'),
)

EVIDENCE = Table(
    'evidence', METADATA,
    Column('id', UUID, primary_key=True),
    Column('test_execution_id', UUID, ForeignKey('test_executions.id', ondelete='CASCADE'), nullable=False),
    Column('step_position', Number),
    Column('kind', enum_column_type(EVIDENCE_KINDS), nullable=False),
    Column('media_type', Unicode(128), nullable=False),
    Column('storage_path', Unicode(512), nullable=False),
    Column('size_bytes', Number),
    Column('sha256', Unicode(64)),
    Column('created_at', UtcTimestamp),
    enum_check('kind', EVIDENCE_KINDS),
    Index(None, 'test_execution_id'),
)

# --------------------------------------------------------------------------- schedules (E6.3c-2)
from sqlalchemy import Boolean as _Boolean  # noqa: E402

from ...domain.schedule import Frequency, MissedPolicy  # noqa: E402

FREQUENCIES, MISSED_POLICIES = _values(Frequency), _values(MissedPolicy)

SCHEDULES = Table(
    'schedules', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('workflow_id', UUID, nullable=False),     # no foreign key: a schedule of a deleted workflow says so
    Column('frequency', enum_column_type(FREQUENCIES), nullable=False),
    Column('time', Unicode(5)),
    Column('weekday', Number, nullable=False, server_default='0'),
    Column('run_at', Unicode(32)),
    Column('interval_minutes', Number),
    Column('timezone', Unicode(64), nullable=False),
    Column('enabled', _Boolean, nullable=False),
    Column('missed_policy', enum_column_type(MISSED_POLICIES), nullable=False),
    Column('next_run_at', UtcTimestamp),
    Column('last_trigger_at', UtcTimestamp),
    Column('last_missed_at', UtcTimestamp),
    Column('last_outcome', Unicode(255), nullable=False, server_default=''),
    Column('attributes', Json, nullable=False, server_default='{}'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    enum_check('frequency', FREQUENCIES),
    enum_check('missed_policy', MISSED_POLICIES),
    *json_checks('attributes', nullable=False),
    Index(None, 'project_id'),
    Index(None, 'enabled', 'next_run_at'),
)

# Environments (CR-7): where a test runs (data-model.md: environments)
ENVIRONMENTS = Table(
    'environments', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('name', Unicode(255), nullable=False),
    Column('base_url', Unicode(2000), nullable=False, server_default=''),
    Column('ui_base_url', Unicode(2000), nullable=False, server_default=''),
    Column('variables', Json, nullable=False, server_default='{}'),
    Column('auth', Json, nullable=False, server_default='{}'),
    Column('attributes', Json, nullable=False, server_default='{}'),
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    *json_checks('variables', nullable=False),
    *json_checks('auth', nullable=False),
    *json_checks('attributes', nullable=False),
    Index(None, 'project_id'),
)

DATASETS = Table(
    'datasets', METADATA,
    Column('id', UUID, primary_key=True),
    Column('project_id', UUID, ForeignKey('projects.id'), nullable=False),
    Column('name', Name, nullable=False),
    Column('name_key', Name, nullable=False),
    Column('columns', Json, nullable=False),
    Column('revision', Number, nullable=False, server_default='1'),
    Column('created_by', UUID, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    Column('updated_by', UUID, nullable=False),
    Column('updated_at', UtcTimestamp, nullable=False),
    UniqueConstraint('project_id', 'name_key'),
    *json_checks('columns', nullable=False),
)

DATASET_ROWS = Table(
    'dataset_rows', METADATA,
    Column('id', UUID, primary_key=True),
    Column('dataset_id', UUID, ForeignKey('datasets.id', ondelete='CASCADE'), nullable=False),
    Column('position', Number, nullable=False),
    Column('data', Json, nullable=False),
    *json_checks('data', nullable=False),
    Index(None, 'dataset_id', 'position'),
)
