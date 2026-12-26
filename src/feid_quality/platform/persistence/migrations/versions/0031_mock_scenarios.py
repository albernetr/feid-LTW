"""Delays and scenarios of a mock (WB-23): how long it takes to answer and, per operation, the steps it answers in order.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa

revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None


def upgrade() -> None:
    check = 'ISJSON(rules, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid(rules)'
    with op.batch_alter_table('mocks') as batch:
        batch.add_column(sa.Column('delay_ms', sa.Integer(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('rules', sa.UnicodeText(), nullable=False, server_default='[]'))
        batch.create_check_constraint(op.f('ck_mocks_rules_json'), check)


def downgrade() -> None:
    with op.batch_alter_table('mocks') as batch:
        batch.drop_constraint(op.f('ck_mocks_rules_json'), type_='check')
        batch.drop_column('rules')
        batch.drop_column('delay_ms')
