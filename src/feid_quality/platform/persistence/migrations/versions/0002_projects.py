"""Projects and the artifact code counters.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-26
"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def _json_check(table: str, column: str) -> sa.CheckConstraint:
    function = 'ISJSON({}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    return sa.CheckConstraint(function.format(column), name=op.f(f'ck_{table}_{column}_json'))


def _enum_check(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'{column} IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def upgrade() -> None:
    op.create_table(
        'projects',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('name_key', sa.Unicode(255), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False),
        sa.Column('lifecycle_status', sa.Unicode(32), nullable=False),
        sa.Column('settings', sa.UnicodeText(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_projects'),
        sa.UniqueConstraint('name_key', name='uq_projects_name_key'),
        _enum_check('projects', 'lifecycle_status', ['ACTIVE', 'ARCHIVED']),
        _json_check('projects', 'settings'),
    )
    op.create_table(
        'artifact_code_counters',
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('artifact_type', sa.Unicode(128), nullable=False),
        sa.Column('prefix', sa.Unicode(10), nullable=False),
        sa.Column('next_value', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('project_id', 'artifact_type', name='pk_artifact_code_counters'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE',
                                name='fk_artifact_code_counters_project_id_projects'),
        _enum_check('artifact_code_counters', 'artifact_type',
                    ['REQUIREMENT', 'ACCEPTANCE_CRITERION', 'TEST_SPECIFICATION']),
    )


def downgrade() -> None:
    op.drop_table('artifact_code_counters')
    op.drop_table('projects')
