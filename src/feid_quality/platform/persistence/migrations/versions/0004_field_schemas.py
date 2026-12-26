"""Versioned field schemas (Q-013, Q-014).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

TYPES = ['REQUIREMENT', 'TEST_SPECIFICATION', 'DEFECT']
STATUSES = ['ACTIVE', 'SUPERSEDED', 'ARCHIVED']


def _json_check(table: str, column: str, nullable: bool) -> sa.CheckConstraint:
    function = 'ISJSON({}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    condition = function.format(column)
    if nullable:
        condition = f'{column} IS NULL OR {condition}'
    return sa.CheckConstraint(condition, name=op.f(f'ck_{table}_{column}_json'))


def _enum_check(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'{column} IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def upgrade() -> None:
    op.create_table(
        'field_schemas',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('artifact_type', sa.Unicode(32), nullable=False),
        sa.Column('key', sa.Unicode(128), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False),
        sa.Column('status', sa.Unicode(32), nullable=False),
        sa.Column('is_builtin', sa.Boolean(), nullable=False),
        sa.Column('cloned_from', sa.Unicode(128)),
        sa.Column('definition', sa.UnicodeText(), nullable=False),
        sa.Column('capture_layout', sa.UnicodeText()),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_field_schemas'),
        _enum_check('field_schemas', 'artifact_type', TYPES),
        _enum_check('field_schemas', 'status', STATUSES),
        _json_check('field_schemas', 'definition', nullable=False),
        _json_check('field_schemas', 'capture_layout', nullable=True),
    )
    op.create_index('ix_field_schemas_key_version', 'field_schemas', ['key', 'version'])
    op.create_index('ix_field_schemas_project_id_artifact_type', 'field_schemas', ['project_id', 'artifact_type'])


def downgrade() -> None:
    op.drop_table('field_schemas')
