"""The files a multipart request sends, kept in the database inside their project (WB-5b).

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'attachments',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('filename', sa.Unicode(255), nullable=False),
        sa.Column('content_type', sa.Unicode(255), nullable=False),
        sa.Column('size', sa.Integer, nullable=False),
        sa.Column('content', sa.LargeBinary, nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_attachments')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_attachments_project_id_projects')),
    )
    op.create_index(op.f('ix_attachments_project_id'), 'attachments', ['project_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_attachments_project_id'), table_name='attachments')
    op.drop_table('attachments')
