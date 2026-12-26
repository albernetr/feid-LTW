"""Workflows with their steps (materialization) and suites with their members (test_design), E6.3c-1.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

POLICIES = ['CONTINUE', 'STOP']
MEMBER_TYPES = ['WORKFLOW', 'IMPLEMENTATION']


def _json(table: str, column: str) -> sa.CheckConstraint:
    function = 'ISJSON({}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    return sa.CheckConstraint(function.format(column), name=op.f(f'ck_{table}_{column}_json'))


def _enum(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'{column} IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def _audit() -> list[sa.Column]:
    return [sa.Column('created_by', sa.Unicode(36), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False), sa.Column('updated_at', sa.DateTime(), nullable=False)]


def upgrade() -> None:
    op.create_table(
        'test_workflows',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('title', sa.Unicode(250), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('environment_id', sa.Unicode(36)),
        sa.Column('specification_id', sa.Unicode(36)),
        sa.Column('specification_version', sa.Integer()),
        sa.Column('on_failure', sa.Unicode(32), nullable=False, server_default='CONTINUE'),
        sa.Column('retries', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('retry_delay_s', sa.Float(), nullable=False, server_default='0'),
        sa.Column('variables', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('seq_start', sa.Integer()),
        sa.Column('draws', sa.UnicodeText(), nullable=False, server_default='[]'),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name='pk_test_workflows'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_test_workflows_project_id_projects'),
        sa.ForeignKeyConstraint(['specification_id'], ['test_specifications.id'],
                                name='fk_test_workflows_specification_id_test_specifications'),
        _enum('test_workflows', 'on_failure', POLICIES),
        _json('test_workflows', 'variables'), _json('test_workflows', 'draws'), _json('test_workflows', 'attributes'),
    )
    op.create_index('ix_test_workflows_project_id', 'test_workflows', ['project_id'])
    op.create_index('ix_test_workflows_specification_id', 'test_workflows', ['specification_id'])

    op.create_table(
        'workflow_steps',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('workflow_id', sa.Unicode(36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('alias', sa.Unicode(64), nullable=False),
        sa.Column('implementation_id', sa.Unicode(36), nullable=False),
        sa.Column('environment_id', sa.Unicode(36)),
        sa.Column('enrich', sa.UnicodeText(), nullable=False, server_default='[]'),
        sa.PrimaryKeyConstraint('id', name='pk_workflow_steps'),
        sa.ForeignKeyConstraint(['workflow_id'], ['test_workflows.id'],
                                name='fk_workflow_steps_workflow_id_test_workflows', ondelete='CASCADE'),
        _json('workflow_steps', 'enrich'),
    )
    op.create_index('ix_workflow_steps_workflow_id_position', 'workflow_steps', ['workflow_id', 'position'])
    op.create_index('ix_workflow_steps_implementation_id', 'workflow_steps', ['implementation_id'])

    op.create_table(
        'test_suites',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('title', sa.Unicode(250), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('environment_id', sa.Unicode(36)),
        sa.Column('on_failure', sa.Unicode(32), nullable=False, server_default='CONTINUE'),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name='pk_test_suites'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_test_suites_project_id_projects'),
        _enum('test_suites', 'on_failure', POLICIES), _json('test_suites', 'attributes'),
    )
    op.create_index('ix_test_suites_project_id', 'test_suites', ['project_id'])

    op.create_table(
        'test_suite_items',
        sa.Column('suite_id', sa.Unicode(36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('member_type', sa.Unicode(32), nullable=False),
        sa.Column('member_id', sa.Unicode(36), nullable=False),
        sa.PrimaryKeyConstraint('suite_id', 'position', name='pk_test_suite_items'),
        sa.ForeignKeyConstraint(['suite_id'], ['test_suites.id'], name='fk_test_suite_items_suite_id_test_suites',
                                ondelete='CASCADE'),
        _enum('test_suite_items', 'member_type', MEMBER_TYPES),
    )
    op.create_index('ix_test_suite_items_member_id', 'test_suite_items', ['member_id'])


def downgrade() -> None:
    for table in ('test_suite_items', 'test_suites', 'workflow_steps', 'test_workflows'):
        op.drop_table(table)
