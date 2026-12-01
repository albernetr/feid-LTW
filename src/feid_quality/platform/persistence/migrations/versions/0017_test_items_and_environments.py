"""Test items (modules and components) and environments (test_items, execution; CR-5 to CR-7).

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

KINDS = ['SYSTEM', 'COMPONENT', 'API_OPERATION', 'SCREEN', 'BOT', 'AGENT', 'MCP_SERVER', 'OTHER']


def _enum(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    return sa.CheckConstraint(f'{column} IN (' + ', '.join(f"'{v}'" for v in values) + ')',
                              name=op.f(f'ck_{table}_{column}_enum'))


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def _audit() -> list[sa.Column]:
    return [sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('created_by', sa.Unicode(36), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False)]


def upgrade() -> None:
    op.create_table(
        'test_items',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('parent_id', sa.Unicode(36)),
        sa.Column('kind', sa.Unicode(32), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('definition', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_test_items')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_test_items_project_id_projects')),
        sa.ForeignKeyConstraint(['parent_id'], ['test_items.id'], name=op.f('fk_test_items_parent_id_test_items')),
        _enum('test_items', 'kind', KINDS),
        _json('test_items', 'definition'),
    )
    op.create_index(op.f('ix_test_items_project_id_kind'), 'test_items', ['project_id', 'kind'])
    op.create_table(
        'environments',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('base_url', sa.Unicode(2000), nullable=False, server_default=''),
        sa.Column('ui_base_url', sa.Unicode(2000), nullable=False, server_default=''),
        sa.Column('variables', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('auth', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_environments')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_environments_project_id_projects')),
        _json('environments', 'variables'),
        _json('environments', 'auth'),
        _json('environments', 'attributes'),
    )
    op.create_index(op.f('ix_environments_project_id'), 'environments', ['project_id'])


def downgrade() -> None:
    op.drop_table('environments')
    op.drop_table('test_items')
