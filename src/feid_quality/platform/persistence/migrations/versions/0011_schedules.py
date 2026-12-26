"""Schedules (execution, E6.3c-2).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None

FREQUENCIES = ['daily', 'weekdays', 'weekly', 'once', 'interval']
MISSED_POLICIES = ['run_once', 'skip']


def upgrade() -> None:
    json_check = 'ISJSON(attributes, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid(attributes)'
    op.create_table(
        'schedules',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('workflow_id', sa.Unicode(36), nullable=False),
        sa.Column('frequency', sa.Unicode(32), nullable=False),
        sa.Column('time', sa.Unicode(5)),
        sa.Column('weekday', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('run_at', sa.Unicode(32)),
        sa.Column('interval_minutes', sa.Integer()),
        sa.Column('timezone', sa.Unicode(64), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('missed_policy', sa.Unicode(32), nullable=False),
        sa.Column('next_run_at', sa.DateTime()),
        sa.Column('last_trigger_at', sa.DateTime()),
        sa.Column('last_missed_at', sa.DateTime()),
        sa.Column('last_outcome', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_schedules'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_schedules_project_id_projects'),
        sa.CheckConstraint('frequency IN (' + ', '.join(f"'{v}'" for v in FREQUENCIES) + ')',
                           name=op.f('ck_schedules_frequency_enum')),
        sa.CheckConstraint('missed_policy IN (' + ', '.join(f"'{v}'" for v in MISSED_POLICIES) + ')',
                           name=op.f('ck_schedules_missed_policy_enum')),
        sa.CheckConstraint(json_check, name=op.f('ck_schedules_attributes_json')),
    )
    op.create_index('ix_schedules_project_id', 'schedules', ['project_id'])
    op.create_index('ix_schedules_enabled_next_run_at', 'schedules', ['enabled', 'next_run_at'])


def downgrade() -> None:
    op.drop_table('schedules')
