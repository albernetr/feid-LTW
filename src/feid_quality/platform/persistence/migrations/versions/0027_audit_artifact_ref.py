"""The audit keeps any artifact's id: an observed interface's is a sha1 (40 characters), more than a UUID. SQLite
never checked the length; SQL Server refused the write, and with it the whole operation.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None

INDEX = 'ix_audit_events_artifact_type_artifact_id'


def _width(length: int) -> None:
    if op.get_bind().dialect.name == 'mssql':      # a column in an index cannot change type there
        op.drop_index(INDEX, table_name='audit_events')
        op.alter_column('audit_events', 'artifact_id', type_=sa.Unicode(length), existing_nullable=True)
        op.create_index(INDEX, 'audit_events', ['artifact_type', 'artifact_id'])
    else:
        with op.batch_alter_table('audit_events') as batch:
            batch.alter_column('artifact_id', type_=sa.Unicode(length), existing_nullable=True)


def upgrade() -> None:
    _width(64)


def downgrade() -> None:
    _width(36)
