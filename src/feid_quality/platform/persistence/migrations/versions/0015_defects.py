"""Defects (defects, E6.4a), and code counters for them (DEF-001…).

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None

STATUSES = ['DETECTED', 'CONFIRMED', 'DISPATCHED', 'RESOLVED', 'CLOSED', 'REJECTED', 'DUPLICATE']
SEVERITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
KINDS = ['EXECUTION', 'EXPLORATION', 'MANUAL']
CODED_BEFORE = ['REQUIREMENT', 'ACCEPTANCE_CRITERION', 'TEST_SPECIFICATION']
CODED = [*CODED_BEFORE, 'DEFECT']
COUNTER_CHECK = 'ck_artifact_code_counters_artifact_type_enum'


def _enum(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    return sa.CheckConstraint(f'{column} IN (' + ', '.join(f"'{v}'" for v in values) + ')',
                              name=op.f(f'ck_{table}_{column}_enum'))


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def _counters(values: list[str]) -> None:
    with op.batch_alter_table('artifact_code_counters') as batch:
        batch.drop_constraint(op.f(COUNTER_CHECK), type_='check')
        batch.create_check_constraint(op.f(COUNTER_CHECK),
                                      'artifact_type IN (' + ', '.join(f"'{v}'" for v in values) + ')')


def upgrade() -> None:
    _counters(CODED)
    op.create_table(
        'defects',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('code', sa.Unicode(32)),
        sa.Column('title', sa.Unicode(250), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False),
        sa.Column('status', sa.Unicode(32), nullable=False, server_default='DETECTED'),
        sa.Column('status_note', sa.UnicodeText(), nullable=False),
        sa.Column('severity', sa.Unicode(32), nullable=False, server_default='MEDIUM'),
        sa.Column('priority', sa.Unicode(32), nullable=False, server_default='MEDIUM'),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('failure_brief', sa.UnicodeText(), nullable=False),
        sa.Column('detection_kind', sa.Unicode(32), nullable=False, server_default='MANUAL'),
        sa.Column('detected_in_execution_id', sa.Unicode(36)),
        sa.Column('detected_in_record_id', sa.Unicode(36)),
        sa.Column('detected_by_implementation_id', sa.Unicode(36)),
        sa.Column('detected_in_workflow_id', sa.Unicode(36)),
        sa.Column('detected_environment_id', sa.Unicode(36)),
        sa.Column('detected_at', sa.DateTime()),
        sa.Column('duplicate_of_id', sa.Unicode(36)),
        sa.Column('verifications', sa.UnicodeText(), nullable=False),
        sa.Column('schema_ref', sa.Unicode(128), nullable=False),
        sa.Column('schema_version', sa.Integer(), nullable=False),
        sa.Column('attributes', sa.UnicodeText(), nullable=False),
        sa.Column('tags', sa.UnicodeText(), nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_defects')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_defects_project_id_projects')),
        sa.ForeignKeyConstraint(['duplicate_of_id'], ['defects.id'], name=op.f('fk_defects_duplicate_of_id_defects')),
        _enum('defects', 'status', STATUSES),
        _enum('defects', 'severity', SEVERITIES),
        _enum('defects', 'priority', PRIORITIES),
        _enum('defects', 'detection_kind', KINDS),
        _json('defects', 'failure_brief'),
        _json('defects', 'verifications'),
        _json('defects', 'attributes'),
        _json('defects', 'tags'),
    )
    op.create_index(op.f('ix_defects_project_id_status'), 'defects', ['project_id', 'status'])
    op.create_index(op.f('ix_defects_project_id_code'), 'defects', ['project_id', 'code'])
    op.create_index(op.f('ix_defects_detected_by_implementation_id'), 'defects', ['detected_by_implementation_id'])


def downgrade() -> None:
    op.drop_table('defects')
    op.get_bind().execute(sa.text("DELETE FROM artifact_code_counters WHERE artifact_type = 'DEFECT'"))
    _counters(CODED_BEFORE)
