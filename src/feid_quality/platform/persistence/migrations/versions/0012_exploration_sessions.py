"""Exploration sessions and records: the workbench history (exploration, E6.2b-2a).

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

SCOPES = ['USER', 'PROJECT']
KINDS = ['HTTP', 'CONVERSATION']
STATUSES = ['OPEN', 'CLOSED']


def _enum(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    return sa.CheckConstraint(f'{column} IN (' + ', '.join(f"'{v}'" for v in values) + ')',
                              name=op.f(f'ck_{table}_{column}_enum'))


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def upgrade() -> None:
    op.create_table(
        'exploration_sessions',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('scope', sa.Unicode(32), nullable=False, server_default='USER'),
        sa.Column('owner_id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('kind', sa.Unicode(32), nullable=False),
        sa.Column('title', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('environment_id', sa.Unicode(36)),
        sa.Column('test_item_id', sa.Unicode(36)),
        sa.Column('status', sa.Unicode(32), nullable=False, server_default='OPEN'),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('last_activity_at', sa.DateTime()),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.PrimaryKeyConstraint('id', name='pk_exploration_sessions'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_exploration_sessions_project_id_projects'),
        _enum('exploration_sessions', 'scope', SCOPES),
        _enum('exploration_sessions', 'kind', KINDS),
        _enum('exploration_sessions', 'status', STATUSES),
        _json('exploration_sessions', 'attributes'),
    )
    op.create_index('ix_exploration_sessions_owner_id_project_id_kind', 'exploration_sessions',
                    ['owner_id', 'project_id', 'kind'])
    op.create_index('ix_exploration_sessions_project_id', 'exploration_sessions', ['project_id'])
    op.create_table(
        'exploration_records',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('session_id', sa.Unicode(36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('occurred_at', sa.DateTime(), nullable=False),
        sa.Column('request', sa.UnicodeText(), nullable=False),
        sa.Column('response', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('summary', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('starred', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('note', sa.UnicodeText(), nullable=False, server_default=''),
        sa.PrimaryKeyConstraint('id', name='pk_exploration_records'),
        sa.ForeignKeyConstraint(['session_id'], ['exploration_sessions.id'], ondelete='CASCADE',
                                name='fk_exploration_records_session_id_exploration_sessions'),
        _json('exploration_records', 'request'),
        _json('exploration_records', 'response'),
        _json('exploration_records', 'summary'),
    )
    op.create_index('ix_exploration_records_session_id_occurred_at', 'exploration_records',
                    ['session_id', 'occurred_at'])


def downgrade() -> None:
    op.drop_table('exploration_records')
    op.drop_table('exploration_sessions')
