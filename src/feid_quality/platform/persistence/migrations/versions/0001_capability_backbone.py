"""Capability backbone: audit events, artifact versions, domain events outbox and idempotency keys.

Revision ID: 0001
Revises:
Create Date: 2026-11-26
"""
from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def _json_check(table: str, column: str, nullable: bool) -> sa.CheckConstraint:
    function = 'ISJSON({}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    condition = function.format(column)
    if nullable:
        condition = f'{column} IS NULL OR {condition}'
    return sa.CheckConstraint(condition, name=op.f(f'ck_{table}_{column}_json'))


def _enum_check(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'{column} IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def upgrade() -> None:
    op.create_table(
        'audit_events',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('occurred_at', sa.DateTime(), nullable=False),
        sa.Column('actor_id', sa.Unicode(36), nullable=False),
        sa.Column('capability_id', sa.Unicode(128), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('artifact_type', sa.Unicode(128)),
        sa.Column('artifact_id', sa.Unicode(36)),
        sa.Column('artifact_version', sa.Integer()),
        sa.Column('outcome', sa.Unicode(32), nullable=False),
        sa.Column('correlation_id', sa.Unicode(36), nullable=False),
        sa.Column('details', sa.UnicodeText(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_audit_events'),
        _enum_check('audit_events', 'outcome', ['SUCCESS', 'DENIED', 'ERROR']),
        _json_check('audit_events', 'details', nullable=False),
    )
    op.create_index('ix_audit_events_occurred_at', 'audit_events', ['occurred_at'])
    op.create_index('ix_audit_events_artifact_type_artifact_id', 'audit_events', ['artifact_type', 'artifact_id'])
    op.create_index('ix_audit_events_project_id_occurred_at', 'audit_events', ['project_id', 'occurred_at'])

    op.create_table(
        'artifact_versions',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('artifact_type', sa.Unicode(128), nullable=False),
        sa.Column('artifact_id', sa.Unicode(36), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('snapshot', sa.UnicodeText(), nullable=False),
        sa.Column('change_summary', sa.UnicodeText()),
        sa.Column('origin', sa.Unicode(32), nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_artifact_versions'),
        sa.UniqueConstraint('artifact_type', 'artifact_id', 'version',
                            name='uq_artifact_versions_artifact_type_artifact_id_version'),
        _enum_check('artifact_versions', 'origin', ['USER', 'AGENT', 'MIGRATION']),
        _json_check('artifact_versions', 'snapshot', nullable=False),
    )

    op.create_table(
        'domain_events_outbox',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('occurred_at', sa.DateTime(), nullable=False),
        sa.Column('event_type', sa.Unicode(128), nullable=False),
        sa.Column('aggregate_type', sa.Unicode(128), nullable=False),
        sa.Column('aggregate_id', sa.Unicode(36), nullable=False),
        sa.Column('correlation_id', sa.Unicode(36), nullable=False),
        sa.Column('payload', sa.UnicodeText(), nullable=False),
        sa.Column('processed_at', sa.DateTime()),
        sa.PrimaryKeyConstraint('id', name='pk_domain_events_outbox'),
        _json_check('domain_events_outbox', 'payload', nullable=False),
    )
    op.create_index('ix_domain_events_outbox_processed_at_occurred_at', 'domain_events_outbox',
                    ['processed_at', 'occurred_at'])

    op.create_table(
        'idempotency_keys',
        sa.Column('actor_id', sa.Unicode(36), nullable=False),
        sa.Column('idempotency_key', sa.Unicode(128), nullable=False),
        sa.Column('capability_id', sa.Unicode(128), nullable=False),
        sa.Column('response', sa.UnicodeText(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('actor_id', 'idempotency_key', name='pk_idempotency_keys'),
        _json_check('idempotency_keys', 'response', nullable=False),
    )


def downgrade() -> None:
    op.drop_table('idempotency_keys')
    op.drop_index('ix_domain_events_outbox_processed_at_occurred_at', table_name='domain_events_outbox')
    op.drop_table('domain_events_outbox')
    op.drop_table('artifact_versions')
    op.drop_index('ix_audit_events_project_id_occurred_at', table_name='audit_events')
    op.drop_index('ix_audit_events_artifact_type_artifact_id', table_name='audit_events')
    op.drop_index('ix_audit_events_occurred_at', table_name='audit_events')
    op.drop_table('audit_events')
