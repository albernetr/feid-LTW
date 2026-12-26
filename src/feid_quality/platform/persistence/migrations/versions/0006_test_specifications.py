"""Test specifications and their steps (E6.1).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

STATUSES = ['DRAFT', 'IN_REVIEW', 'APPROVED', 'ACTIVE', 'DEPRECATED', 'ARCHIVED']
PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
TYPES = ['FUNCTIONAL', 'REGRESSION', 'SMOKE', 'EXPLORATORY']


def _json_check(table: str, column: str) -> sa.CheckConstraint:
    function = 'ISJSON({}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    return sa.CheckConstraint(function.format(column), name=op.f(f'ck_{table}_{column}_json'))


def _enum_check(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'{column} IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def upgrade() -> None:
    op.create_table(
        'test_specifications',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('code', sa.Unicode(32)),
        sa.Column('title', sa.Unicode(250), nullable=False),
        sa.Column('preconditions', sa.UnicodeText(), nullable=False),
        sa.Column('lifecycle_status', sa.Unicode(32), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('priority', sa.Unicode(32), nullable=False),
        sa.Column('test_type', sa.Unicode(32), nullable=False),
        sa.Column('feature_id', sa.Unicode(36)),
        sa.Column('schema_ref', sa.Unicode(128), nullable=False),
        sa.Column('schema_version', sa.Integer(), nullable=False),
        sa.Column('attributes', sa.UnicodeText(), nullable=False),
        sa.Column('tags', sa.UnicodeText(), nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_test_specifications'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_test_specifications_project_id_projects'),
        _enum_check('test_specifications', 'lifecycle_status', STATUSES),
        _enum_check('test_specifications', 'priority', PRIORITIES),
        _enum_check('test_specifications', 'test_type', TYPES),
        _json_check('test_specifications', 'attributes'),
        _json_check('test_specifications', 'tags'),
    )
    op.create_index('ix_test_specifications_project_id_created_at', 'test_specifications', ['project_id', 'created_at'])
    op.create_index('ix_test_specifications_project_id_code', 'test_specifications', ['project_id', 'code'])

    op.create_table(
        'test_steps',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('specification_id', sa.Unicode(36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('action', sa.UnicodeText(), nullable=False),
        sa.Column('expected', sa.UnicodeText(), nullable=False),
        sa.Column('data', sa.UnicodeText(), nullable=False),
        sa.Column('mapping', sa.UnicodeText(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_test_steps'),
        sa.ForeignKeyConstraint(['specification_id'], ['test_specifications.id'], ondelete='CASCADE',
                                name='fk_test_steps_specification_id_test_specifications'),
        _json_check('test_steps', 'data'),
        _json_check('test_steps', 'mapping'),
    )
    op.create_index('ix_test_steps_specification_id_position', 'test_steps', ['specification_id', 'position'])


def downgrade() -> None:
    op.drop_table('test_steps')
    op.drop_table('test_specifications')
