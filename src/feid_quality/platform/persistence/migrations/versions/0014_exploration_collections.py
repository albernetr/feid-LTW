"""Collections and their items: what someone keeps at hand without it being a test (exploration, E6.2b-2f).

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None

SCOPES = ['USER', 'PROJECT']
KINDS = ['HTTP', 'UI', 'CONVERSATION']


def _enum(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    return sa.CheckConstraint(f'{column} IN (' + ', '.join(f"'{v}'" for v in values) + ')',
                              name=op.f(f'ck_{table}_{column}_enum'))


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def upgrade() -> None:
    op.create_table(
        'exploration_collections',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('scope', sa.Unicode(32), nullable=False, server_default='USER'),
        sa.Column('owner_id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('title', sa.Unicode(255), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_exploration_collections')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'],
                                name=op.f('fk_exploration_collections_project_id_projects')),
        _enum('exploration_collections', 'scope', SCOPES),
        _json('exploration_collections', 'attributes'),
    )
    op.create_index(op.f('ix_exploration_collections_project_id_scope'), 'exploration_collections',
                    ['project_id', 'scope'])
    op.create_index(op.f('ix_exploration_collections_owner_id'), 'exploration_collections', ['owner_id'])
    op.create_table(
        'exploration_collection_items',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('collection_id', sa.Unicode(36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('kind', sa.Unicode(32), nullable=False),
        sa.Column('title', sa.Unicode(255), nullable=False),
        sa.Column('request', sa.UnicodeText(), nullable=False),
        sa.Column('response', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('summary', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('note', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('source_record_id', sa.Unicode(36)),
        sa.Column('converted_to', sa.Unicode(36)),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_exploration_collection_items')),
        sa.ForeignKeyConstraint(['collection_id'], ['exploration_collections.id'], ondelete='CASCADE',
                                name=op.f('fk_exploration_collection_items_collection_id_exploration_collections')),
        _enum('exploration_collection_items', 'kind', KINDS),
        _json('exploration_collection_items', 'request'),
        _json('exploration_collection_items', 'response'),
        _json('exploration_collection_items', 'summary'),
    )
    op.create_index(op.f('ix_exploration_collection_items_collection_id_position'), 'exploration_collection_items',
                    ['collection_id', 'position'])


def downgrade() -> None:
    op.drop_table('exploration_collection_items')
    op.drop_table('exploration_collections')
