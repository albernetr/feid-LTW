"""Document templates (E5.3).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

TARGETS = ['USER_STORY', 'TEST_CASE', 'SPECIFICATION', 'SUITE', 'EXECUTABLE_CASE', 'EVIDENCE', 'TRACEABILITY_MATRIX']
STATUSES = ['ACTIVE', 'ARCHIVED']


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
        'document_templates',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('key', sa.Unicode(128), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False),
        sa.Column('target', sa.Unicode(32), nullable=False),
        sa.Column('status', sa.Unicode(32), nullable=False),
        sa.Column('is_builtin', sa.Boolean(), nullable=False),
        sa.Column('cloned_from', sa.Unicode(128)),
        sa.Column('header', sa.UnicodeText()),
        sa.Column('body', sa.UnicodeText(), nullable=False),
        sa.Column('footer', sa.UnicodeText()),
        sa.Column('schema_refs', sa.UnicodeText(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_document_templates'),
        _enum_check('document_templates', 'target', TARGETS),
        _enum_check('document_templates', 'status', STATUSES),
        _json_check('document_templates', 'header', nullable=True),
        _json_check('document_templates', 'body', nullable=False),
        _json_check('document_templates', 'footer', nullable=True),
        _json_check('document_templates', 'schema_refs', nullable=False),
    )
    op.create_index('ix_document_templates_key', 'document_templates', ['key'])
    op.create_index('ix_document_templates_project_id_target', 'document_templates', ['project_id', 'target'])


def downgrade() -> None:
    op.drop_table('document_templates')
