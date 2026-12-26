"""Who acted as «v1-local» and «v1-migration» is `local` and `migration` (CR-30).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None

NAMES = {'v1-local': 'local', 'v1-migration': 'migration'}
WHO = ('created_by', 'updated_by', 'actor_id', 'owner_id', 'requested_by', 'executed_by', 'dispatched_by')
ACTIVE = 'active_project_id:'


def _rename(names: dict[str, str]) -> None:
    inspector = sa.inspect(op.get_bind())
    for table in inspector.get_table_names():
        for column in [c['name'] for c in inspector.get_columns(table) if c['name'] in WHO]:
            found = sa.table(table, sa.column(column))
            for old, new in names.items():
                op.execute(sa.update(found).where(found.c[column] == old).values({column: new}))
    settings = sa.table('settings', sa.column('id'))
    for old, new in names.items():
        op.execute(sa.update(settings).where(settings.c.id == ACTIVE + old).values(id=ACTIVE + new))


def upgrade() -> None:
    _rename(NAMES)


def downgrade() -> None:
    _rename({new: old for old, new in NAMES.items()})
