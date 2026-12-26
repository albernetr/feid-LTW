"""The folder of a collection item: what is imported from Postman, Bruno or Insomnia keeps its folders (WB-10).

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('exploration_collection_items') as batch:
        batch.add_column(sa.Column('folder', sa.Unicode(1000), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('exploration_collection_items') as batch:
        batch.drop_column('folder')
