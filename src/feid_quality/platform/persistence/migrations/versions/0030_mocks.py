"""The mock servers of a project (WB-23): a port on this machine that answers as a component's contract says.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa

revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'mocks',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('listen_port', sa.Integer(), nullable=False),
        sa.Column('test_item_id', sa.Unicode(36), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_mocks')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_mocks_project_id_projects')),
        sa.UniqueConstraint('listen_port', name=op.f('uq_mocks_listen_port')),
    )
    op.create_index(op.f('ix_mocks_project_id'), 'mocks', ['project_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_mocks_project_id'), table_name='mocks')
    op.drop_table('mocks')
