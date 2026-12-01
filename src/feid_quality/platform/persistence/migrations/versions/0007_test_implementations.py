"""Test implementations and their steps (E6.2a); where a test specification came from.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

KINDS = ['MANUAL', 'HTTP', 'UI', 'CONVERSATION']
SOURCES = ['MANUAL', 'AI', 'IMPORT', 'AGENT']


def _json_check(table: str, column: str) -> sa.CheckConstraint:
    function = 'ISJSON({}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    return sa.CheckConstraint(function.format(column), name=op.f(f'ck_{table}_{column}_json'))


def _enum_check(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'{column} IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def upgrade() -> None:
    # A plain ADD COLUMN, never a batch rebuild: on SQLite a rebuild drops the table, and its ON DELETE CASCADE
    # would take every test step with it. SQLite cannot add a CHECK to an existing table; the other dialects do.
    op.add_column('test_specifications', sa.Column('source', sa.Unicode(32), nullable=False, server_default='MANUAL'))
    if op.get_bind().dialect.name != 'sqlite':
        op.create_check_constraint(op.f('ck_test_specifications_source_enum'), 'test_specifications',
                                   'source IN (' + ', '.join(f"'{v}'" for v in SOURCES) + ')')

    op.create_table(
        'test_implementations',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('specification_id', sa.Unicode(36), nullable=False),
        sa.Column('specification_version', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('linked_case_id', sa.Unicode(36)),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_test_implementations'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_test_implementations_project_id_projects'),
        sa.ForeignKeyConstraint(['specification_id'], ['test_specifications.id'],
                                name='fk_test_implementations_specification_id_test_specifications'),
    )
    op.create_index('ix_test_implementations_specification_id', 'test_implementations', ['specification_id'])
    op.create_index('ix_test_implementations_project_id', 'test_implementations', ['project_id'])

    op.create_table(
        'implementation_steps',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('implementation_id', sa.Unicode(36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('test_step_id', sa.Unicode(36), nullable=False),
        sa.Column('kind', sa.Unicode(32), nullable=False),
        sa.Column('technical', sa.UnicodeText(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_implementation_steps'),
        sa.ForeignKeyConstraint(['implementation_id'], ['test_implementations.id'], ondelete='CASCADE',
                                name='fk_implementation_steps_implementation_id_test_implementations'),
        _enum_check('implementation_steps', 'kind', KINDS),
        _json_check('implementation_steps', 'technical'),
    )
    op.create_index('ix_implementation_steps_implementation_id_position', 'implementation_steps',
                    ['implementation_id', 'position'])


def downgrade() -> None:
    op.drop_table('implementation_steps')
    op.drop_table('test_implementations')
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_constraint(op.f('ck_test_specifications_source_enum'), 'test_specifications', type_='check')
    op.drop_column('test_specifications', 'source')
