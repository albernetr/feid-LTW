"""Runs and executions with their steps, evaluations and evidence (E6.3a).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

TRIGGERS = ['MANUAL', 'SCHEDULED', 'API', 'AGENT', 'RETEST']
TARGETS = ['IMPLEMENTATION', 'WORKFLOW', 'SUITE', 'PLAN', 'SELECTION', 'CAPTURE']
STATUSES = ['PENDING', 'RUNNING', 'FINISHED']
OUTCOMES = ['PASSED', 'FAILED', 'ERROR', 'SKIPPED', 'CANCELLED']
EVALUATION_KINDS = ['DETERMINISTIC', 'SEMANTIC']
EVIDENCE_KINDS = ['SCREENSHOT', 'TRACE', 'VIDEO', 'HTTP_EXCHANGE', 'LOG', 'FILE']


def _json(table: str, column: str, nullable: bool = False) -> sa.CheckConstraint:
    null = f'{column} IS NULL OR ' if nullable else ''
    function = 'ISJSON("{}", VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    return sa.CheckConstraint(null + function.format(column), name=op.f(f'ck_{table}_{column}_json'))


def _enum(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'"{column}" IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def _id() -> sa.Column:
    return sa.Column('id', sa.Unicode(36), nullable=False)


def upgrade() -> None:
    op.create_table(
        'test_runs',
        _id(),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('parent_run_id', sa.Unicode(36)),
        sa.Column('trigger', sa.Unicode(32), nullable=False),
        sa.Column('requested_by', sa.Unicode(36)),
        sa.Column('target_type', sa.Unicode(32), nullable=False),
        sa.Column('target_id', sa.Unicode(36)),
        sa.Column('environment_id', sa.Unicode(36)),
        sa.Column('execution_status', sa.Unicode(32), nullable=False),
        sa.Column('outcome', sa.Unicode(32)),
        sa.Column('summary', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('correlation_id', sa.Unicode(36), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime()),
        sa.Column('duration_ms', sa.Float()),
        sa.PrimaryKeyConstraint('id', name='pk_test_runs'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_test_runs_project_id_projects'),
        sa.ForeignKeyConstraint(['parent_run_id'], ['test_runs.id'], name='fk_test_runs_parent_run_id_test_runs',
                                ondelete=None if op.get_bind().dialect.name == 'mssql' else 'CASCADE'),   # SQL Server refuses it on itself
        _enum('test_runs', 'trigger', TRIGGERS), _enum('test_runs', 'target_type', TARGETS),
        _enum('test_runs', 'execution_status', STATUSES), _enum('test_runs', 'outcome', OUTCOMES),
        _json('test_runs', 'summary'), _json('test_runs', 'attributes'),
    )
    op.create_index('ix_test_runs_project_id_started_at', 'test_runs', ['project_id', 'started_at'])
    op.create_index('ix_test_runs_target_type_target_id', 'test_runs', ['target_type', 'target_id'])
    op.create_index('ix_test_runs_parent_run_id', 'test_runs', ['parent_run_id'])

    op.create_table(
        'test_executions',
        _id(),
        sa.Column('test_run_id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('implementation_id', sa.Unicode(36)),
        sa.Column('implementation_version', sa.Integer()),
        sa.Column('specification_id', sa.Unicode(36)),
        sa.Column('specification_version', sa.Integer()),
        sa.Column('environment_id', sa.Unicode(36)),
        sa.Column('executed_by', sa.Unicode(36)),
        sa.Column('position', sa.Integer()),
        sa.Column('execution_status', sa.Unicode(32), nullable=False),
        sa.Column('outcome', sa.Unicode(32)),
        sa.Column('effective_configuration', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('error_message', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('metrics', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime()),
        sa.Column('duration_ms', sa.Float()),
        sa.PrimaryKeyConstraint('id', name='pk_test_executions'),
        sa.ForeignKeyConstraint(['test_run_id'], ['test_runs.id'], name='fk_test_executions_test_run_id_test_runs',
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_test_executions_project_id_projects'),
        _enum('test_executions', 'execution_status', STATUSES), _enum('test_executions', 'outcome', OUTCOMES),
        _json('test_executions', 'effective_configuration'), _json('test_executions', 'metrics'),
        _json('test_executions', 'attributes'),
    )
    op.create_index('ix_test_executions_test_run_id_position', 'test_executions', ['test_run_id', 'position'])
    op.create_index('ix_test_executions_implementation_id_started_at', 'test_executions',
                    ['implementation_id', 'started_at'])
    op.create_index('ix_test_executions_project_id_started_at', 'test_executions', ['project_id', 'started_at'])

    op.create_table(
        'step_executions',
        _id(),
        sa.Column('test_execution_id', sa.Unicode(36), nullable=False),
        sa.Column('implementation_step_id', sa.Unicode(36)),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('outcome', sa.Unicode(32)),
        sa.Column('request', sa.UnicodeText()),
        sa.Column('response', sa.UnicodeText()),
        sa.Column('extracted', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('duration_ms', sa.Float()),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.PrimaryKeyConstraint('id', name='pk_step_executions'),
        sa.ForeignKeyConstraint(['test_execution_id'], ['test_executions.id'],
                                name='fk_step_executions_test_execution_id_test_executions', ondelete='CASCADE'),
        _enum('step_executions', 'outcome', OUTCOMES),
        _json('step_executions', 'request', True), _json('step_executions', 'response', True),
        _json('step_executions', 'extracted'), _json('step_executions', 'attributes'),
    )
    op.create_index('ix_step_executions_test_execution_id_position', 'step_executions',
                    ['test_execution_id', 'position'])

    op.create_table(
        'evaluations',
        _id(),
        sa.Column('test_execution_id', sa.Unicode(36), nullable=False),
        sa.Column('step_position', sa.Integer()),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('kind', sa.Unicode(32), nullable=False),
        sa.Column('rule', sa.UnicodeText(), nullable=False),
        sa.Column('passed', sa.Boolean(), nullable=False),
        sa.Column('actual', sa.UnicodeText()),
        sa.Column('message', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('evaluator', sa.Unicode(255)),
        sa.PrimaryKeyConstraint('id', name='pk_evaluations'),
        sa.ForeignKeyConstraint(['test_execution_id'], ['test_executions.id'],
                                name='fk_evaluations_test_execution_id_test_executions', ondelete='CASCADE'),
        _enum('evaluations', 'kind', EVALUATION_KINDS),
        _json('evaluations', 'rule'), _json('evaluations', 'actual', True),
    )
    op.create_index('ix_evaluations_test_execution_id_position', 'evaluations', ['test_execution_id', 'position'])

    op.create_table(
        'evidence',
        _id(),
        sa.Column('test_execution_id', sa.Unicode(36), nullable=False),
        sa.Column('step_position', sa.Integer()),
        sa.Column('kind', sa.Unicode(32), nullable=False),
        sa.Column('media_type', sa.Unicode(128), nullable=False),
        sa.Column('storage_path', sa.Unicode(512), nullable=False),
        sa.Column('size_bytes', sa.Integer()),
        sa.Column('sha256', sa.Unicode(64)),
        sa.Column('created_at', sa.DateTime()),
        sa.PrimaryKeyConstraint('id', name='pk_evidence'),
        sa.ForeignKeyConstraint(['test_execution_id'], ['test_executions.id'],
                                name='fk_evidence_test_execution_id_test_executions', ondelete='CASCADE'),
        _enum('evidence', 'kind', EVIDENCE_KINDS),
    )
    op.create_index('ix_evidence_test_execution_id', 'evidence', ['test_execution_id'])


def downgrade() -> None:
    for table in ('evidence', 'evaluations', 'step_executions', 'test_executions', 'test_runs'):
        op.drop_table(table)
