"""Requirements, their acceptance criteria and trace links.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

STATUSES = ['DRAFT', 'IN_REVIEW', 'APPROVED', 'ACTIVE', 'DEPRECATED', 'ARCHIVED']
PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
TYPES = ['BUSINESS', 'FUNCTIONAL', 'NON_FUNCTIONAL', 'TECHNICAL', 'REGULATORY', 'CONSTRAINT']
FORMATS = ['FREE_TEXT', 'GHERKIN', 'CHECKLIST', 'FORMAL_EXPRESSION', 'OTHER']
LINK_TYPES = ['VERIFIES', 'IMPLEMENTS', 'EXECUTES', 'DETECTED_IN', 'DERIVED_FROM', 'DEPENDS_ON']
LINK_ORIGINS = ['EXPLICIT', 'DERIVED', 'MIGRATED']


def _json_check(table: str, column: str) -> sa.CheckConstraint:
    function = 'ISJSON({}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid({})'
    return sa.CheckConstraint(function.format(column), name=op.f(f'ck_{table}_{column}_json'))


def _enum_check(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f'{column} IN ({allowed})', name=op.f(f'ck_{table}_{column}_enum'))


def upgrade() -> None:
    op.create_table(
        'requirements',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('code', sa.Unicode(32)),
        sa.Column('title', sa.Unicode(250), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False),
        sa.Column('lifecycle_status', sa.Unicode(32), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('requirement_type', sa.Unicode(32), nullable=False),
        sa.Column('priority', sa.Unicode(32), nullable=False),
        sa.Column('parent_id', sa.Unicode(36)),
        sa.Column('level', sa.Unicode(128)),
        sa.Column('feature_id', sa.Unicode(36)),
        sa.Column('schema_ref', sa.Unicode(128), nullable=False),
        sa.Column('schema_version', sa.Integer(), nullable=False),
        sa.Column('attributes', sa.UnicodeText(), nullable=False),
        sa.Column('tags', sa.UnicodeText(), nullable=False),
        sa.Column('external_refs', sa.UnicodeText(), nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_requirements'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_requirements_project_id_projects'),
        sa.ForeignKeyConstraint(['parent_id'], ['requirements.id'], name='fk_requirements_parent_id_requirements'),
        _enum_check('requirements', 'lifecycle_status', STATUSES),
        _enum_check('requirements', 'requirement_type', TYPES),
        _enum_check('requirements', 'priority', PRIORITIES),
        _json_check('requirements', 'attributes'),
        _json_check('requirements', 'tags'),
        _json_check('requirements', 'external_refs'),
    )
    op.create_index('ix_requirements_project_id_created_at', 'requirements', ['project_id', 'created_at'])
    op.create_index('ix_requirements_project_id_code', 'requirements', ['project_id', 'code'])

    op.create_table(
        'acceptance_criteria',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('requirement_id', sa.Unicode(36), nullable=False),
        sa.Column('code', sa.Unicode(32)),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('text', sa.UnicodeText(), nullable=False),
        sa.Column('format', sa.Unicode(32), nullable=False),
        sa.Column('attributes', sa.UnicodeText(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_acceptance_criteria'),
        sa.ForeignKeyConstraint(['requirement_id'], ['requirements.id'], ondelete='CASCADE',
                                name='fk_acceptance_criteria_requirement_id_requirements'),
        _enum_check('acceptance_criteria', 'format', FORMATS),
        _json_check('acceptance_criteria', 'attributes'),
    )
    op.create_index('ix_acceptance_criteria_requirement_id_position', 'acceptance_criteria',
                    ['requirement_id', 'position'])

    op.create_table(
        'trace_links',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('link_type', sa.Unicode(32), nullable=False),
        sa.Column('source_type', sa.Unicode(128), nullable=False),
        sa.Column('source_id', sa.Unicode(36), nullable=False),
        sa.Column('source_version', sa.Integer()),
        sa.Column('target_type', sa.Unicode(128), nullable=False),
        sa.Column('target_id', sa.Unicode(36), nullable=False),
        sa.Column('target_version', sa.Integer()),
        sa.Column('origin', sa.Unicode(32), nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_trace_links'),
        sa.UniqueConstraint('source_type', 'source_id', 'target_type', 'target_id', 'link_type',
                            name='uq_trace_links_source_type_source_id_target_type_target_id_link_type'),
        _enum_check('trace_links', 'link_type', LINK_TYPES),
        _enum_check('trace_links', 'origin', LINK_ORIGINS),
    )
    op.create_index('ix_trace_links_target_type_target_id', 'trace_links', ['target_type', 'target_id'])
    op.create_index('ix_trace_links_project_id_link_type', 'trace_links', ['project_id', 'link_type'])


def downgrade() -> None:
    op.drop_table('trace_links')
    op.drop_table('acceptance_criteria')
    op.drop_table('requirements')
