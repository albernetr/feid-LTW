"""Exploration sessions of kind UI: a browser test tried in the workbench (exploration, E6.2b-2c).

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

NAME = 'ck_exploration_sessions_kind_enum'


def _check(kinds: list[str]) -> str:
    return 'kind IN (' + ', '.join(f"'{k}'" for k in kinds) + ')'


def _stash(bind) -> list[dict]:
    """SQLite rebuilds the table to change a check: its records (ON DELETE CASCADE) are set aside and put back."""
    return [dict(r) for r in bind.execute(sa.text('SELECT * FROM exploration_records')).mappings()]


def _restore(bind, rows: list[dict]) -> None:
    present = {r[0] for r in bind.execute(sa.text('SELECT id FROM exploration_records'))}
    missing = [r for r in rows if r['id'] not in present]
    if missing:
        columns = list(missing[0])
        bind.execute(sa.text(f'INSERT INTO exploration_records ({", ".join(columns)}) VALUES '
                             f'({", ".join(":" + c for c in columns)})'), missing)


def _replace(kinds: list[str]) -> None:
    bind = op.get_bind()
    rows = _stash(bind)
    with op.batch_alter_table('exploration_sessions') as batch:
        batch.drop_constraint(op.f(NAME), type_='check')
        batch.create_check_constraint(op.f(NAME), _check(kinds))
    _restore(bind, rows)


def upgrade() -> None:
    _replace(['HTTP', 'UI', 'CONVERSATION'])


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM exploration_sessions WHERE kind = 'UI'"))
    _replace(['HTTP', 'CONVERSATION'])
