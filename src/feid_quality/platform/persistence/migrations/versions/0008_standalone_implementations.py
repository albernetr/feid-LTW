"""Implementations on their own (E6.2b, A′): a title, a default environment, tags, settings and attributes; the
specification and the test step become optional. A link to a v1 executable case is kept in the attributes until
the one-time load of the v1 cases turns it into the case's own IMPLEMENTS.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

STEP_COLUMNS = ('id', 'implementation_id', 'position', 'test_step_id', 'kind', 'technical')


def _json(column: str) -> str:
    return f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'


def _stash_steps(bind) -> list[dict]:
    """On SQLite a batch rebuild drops the parent table, and ON DELETE CASCADE takes every step with it: the
    steps are kept aside first and put back afterwards (a no-op where the rows survive)."""
    return [dict(r) for r in bind.execute(sa.text(f'SELECT {", ".join(STEP_COLUMNS)} FROM implementation_steps'))
            .mappings()]


def _restore_steps(bind, rows: list[dict]) -> None:
    present = {r[0] for r in bind.execute(sa.text('SELECT id FROM implementation_steps'))}
    missing = [r for r in rows if r['id'] not in present]
    if missing:
        bind.execute(sa.text(f'INSERT INTO implementation_steps ({", ".join(STEP_COLUMNS)}) VALUES '
                             f'({", ".join(":" + c for c in STEP_COLUMNS)})'), missing)


def upgrade() -> None:
    bind = op.get_bind()
    steps = _stash_steps(bind)
    linked = bind.execute(sa.text('SELECT id, linked_case_id FROM test_implementations '
                                  'WHERE linked_case_id IS NOT NULL')).all()
    with op.batch_alter_table('test_implementations') as batch:
        batch.add_column(sa.Column('title', sa.Unicode(250), nullable=False, server_default=''))
        batch.add_column(sa.Column('environment_id', sa.Unicode(36)))
        batch.add_column(sa.Column('tags', sa.UnicodeText(), nullable=False, server_default='[]'))
        batch.add_column(sa.Column('settings', sa.UnicodeText(), nullable=False, server_default='{}'))
        batch.add_column(sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'))
        batch.alter_column('specification_id', existing_type=sa.Unicode(36), nullable=True)
        batch.alter_column('specification_version', existing_type=sa.Integer(), nullable=True)
        batch.drop_column('linked_case_id')
        for column in ('tags', 'settings', 'attributes'):
            batch.create_check_constraint(op.f(f'ck_test_implementations_{column}_json'), _json(column))
    with op.batch_alter_table('implementation_steps') as batch:
        batch.alter_column('test_step_id', existing_type=sa.Unicode(36), nullable=True)
    _restore_steps(bind, steps)
    for implementation_id, case_id in linked:
        bind.execute(sa.text('UPDATE test_implementations SET attributes = :a WHERE id = :i'),
                     {'a': '{"v1_linked_case_id": "%s"}' % case_id, 'i': implementation_id})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text('DELETE FROM implementation_steps WHERE implementation_id IN '
                         '(SELECT id FROM test_implementations WHERE specification_id IS NULL)'))
    bind.execute(sa.text('DELETE FROM test_implementations WHERE specification_id IS NULL'))
    bind.execute(sa.text('DELETE FROM implementation_steps WHERE test_step_id IS NULL'))
    steps = _stash_steps(bind)
    with op.batch_alter_table('implementation_steps') as batch:
        batch.alter_column('test_step_id', existing_type=sa.Unicode(36), nullable=False)
    with op.batch_alter_table('test_implementations') as batch:
        for column in ('tags', 'settings', 'attributes'):
            batch.drop_constraint(op.f(f'ck_test_implementations_{column}_json'), type_='check')
        batch.add_column(sa.Column('linked_case_id', sa.Unicode(36)))
        batch.alter_column('specification_version', existing_type=sa.Integer(), nullable=False)
        batch.alter_column('specification_id', existing_type=sa.Unicode(36), nullable=False)
        for column in ('attributes', 'settings', 'tags', 'environment_id', 'title'):
            batch.drop_column(column)
    _restore_steps(bind, steps)
