"""Connectors (issue trackers), connectivity policies and defect dispatches (governance, defects; E6.4b).

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None

KINDS = ['STORAGE', 'MODEL', 'ISSUE_TRACKER', 'MCP_SERVER', 'BROWSER']
SCOPES = ['INSTALLATION', 'PROJECT']
DISPATCH_STATUSES = ['PENDING', 'SENT', 'FAILED', 'SYNCED']


def _enum(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    return sa.CheckConstraint(f'{column} IN (' + ', '.join(f"'{v}'" for v in values) + ')',
                              name=op.f(f'ck_{table}_{column}_enum'))


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def upgrade() -> None:
    op.create_table(
        'connectors',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('kind', sa.Unicode(32), nullable=False),
        sa.Column('provider', sa.Unicode(128), nullable=False),
        sa.Column('name', sa.Unicode(250), nullable=False),
        sa.Column('endpoint', sa.Unicode(500)),
        sa.Column('secret_ref', sa.Unicode(64)),
        sa.Column('settings', sa.UnicodeText(), nullable=False),
        sa.Column('is_local', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_connectors')),
        _enum('connectors', 'kind', KINDS),
        _json('connectors', 'settings'),
    )
    op.create_index(op.f('ix_connectors_kind'), 'connectors', ['kind'])
    op.create_table(
        'connectivity_policies',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('scope', sa.Unicode(32), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('connector_id', sa.Unicode(36), nullable=False),
        sa.Column('allowed', sa.Boolean(), nullable=False),
        sa.Column('data_policy', sa.UnicodeText(), nullable=False),
        sa.Column('settings', sa.UnicodeText(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_connectivity_policies')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'],
                                name=op.f('fk_connectivity_policies_project_id_projects')),
        sa.ForeignKeyConstraint(['connector_id'], ['connectors.id'], ondelete='CASCADE',
                                name=op.f('fk_connectivity_policies_connector_id_connectors')),
        _enum('connectivity_policies', 'scope', SCOPES),
        _json('connectivity_policies', 'data_policy'),
        _json('connectivity_policies', 'settings'),
    )
    op.create_index(op.f('ix_connectivity_policies_connector_id_scope'), 'connectivity_policies',
                    ['connector_id', 'scope'])
    op.create_index(op.f('ix_connectivity_policies_project_id'), 'connectivity_policies', ['project_id'])
    op.create_table(
        'defect_dispatches',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('defect_id', sa.Unicode(36), nullable=False),
        sa.Column('connector_id', sa.Unicode(36), nullable=False),
        sa.Column('target', sa.Unicode(250), nullable=False),
        sa.Column('status', sa.Unicode(32), nullable=False, server_default='PENDING'),
        sa.Column('external_id', sa.Unicode(64)),
        sa.Column('external_url', sa.Unicode(500)),
        sa.Column('external_status', sa.Unicode(64), nullable=False, server_default=''),
        sa.Column('external_category', sa.Unicode(16), nullable=False, server_default=''),
        sa.Column('linked', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('error', sa.UnicodeText(), nullable=False),
        sa.Column('dispatched_by', sa.Unicode(36), nullable=False),
        sa.Column('dispatched_at', sa.DateTime(), nullable=False),
        sa.Column('last_synced_at', sa.DateTime()),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_defect_dispatches')),
        sa.ForeignKeyConstraint(['defect_id'], ['defects.id'], ondelete='CASCADE',
                                name=op.f('fk_defect_dispatches_defect_id_defects')),
        _enum('defect_dispatches', 'status', DISPATCH_STATUSES),
    )
    op.create_index(op.f('ix_defect_dispatches_defect_id_dispatched_at'), 'defect_dispatches',
                    ['defect_id', 'dispatched_at'])


def downgrade() -> None:
    op.drop_table('defect_dispatches')
    op.drop_table('connectivity_policies')
    op.drop_table('connectors')
