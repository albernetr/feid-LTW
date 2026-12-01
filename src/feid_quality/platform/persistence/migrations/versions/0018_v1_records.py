"""Records moved from the v1 as they were: features, sequences, datasets, taps, observed interfaces, conversation
explorations, model profiles, user accounts and settings (CR-12, CR-15, CR-16, CR-18, CR-19, CR-25, CR-27).

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None
TABLES = ['features', 'sequences', 'datasets', 'taps', 'observed_interfaces', 'conversation_explorations', 'model_profiles', 'user_accounts', 'settings']


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def upgrade() -> None:
    for table in TABLES:
        op.create_table(
            table,
            sa.Column('id', sa.Unicode(255), nullable=False),
            sa.Column('project_id', sa.Unicode(36)),
            sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
            sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
            sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('created_by', sa.Unicode(36), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id', name=op.f(f'pk_{table}')),
            sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f(f'fk_{table}_project_id_projects')),
            _json(table, 'attributes'),
        )
        op.create_index(op.f(f'ix_{table}_project_id'), table, ['project_id'])


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
