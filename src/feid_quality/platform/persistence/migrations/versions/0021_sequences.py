"""A sequence is an entity of its own: of a project, with its next value, its step and its format; the installation's
{{seq}} is one too, no longer a setting (projects, CR-18). One that had no project goes to the projects whose tests
use it, where it was left; to all of them when none does.

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-30
"""
import json
import uuid

from alembic import op
import sqlalchemy as sa

revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None

AUDIT = ('created_by', 'created_at', 'updated_by', 'updated_at')
INSTALLATION = '00000000-0000-0000-0000-000000000001'
SETTING = 'variable_sequence'


def _audit() -> list[sa.Column]:
    return [sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('created_by', sa.Unicode(36), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False)]


def _table(name: str, *columns: str) -> sa.TableClause:
    return sa.table(name, *(sa.column(c, sa.DateTime()) if c.endswith('_at') else sa.column(c) for c in columns))


def _rows(name: str, *columns: str) -> list[dict]:
    return [dict(r) for r in op.get_bind().execute(sa.select(*_table(name, *columns).c)).mappings()]


def _next(attributes: str) -> int:
    return max(int((json.loads(attributes or '{}') or {}).get('value') or 0) + 1, 0)


def _texts() -> list[tuple[str, str]]:
    """(project, what its tests, flows and environments say)."""
    tests = {i['id']: i['project_id'] for i in _rows('test_implementations', 'id', 'project_id')}
    flows = {w['id']: w['project_id'] for w in _rows('test_workflows', 'id', 'project_id')}
    texts = [(tests.get(s['implementation_id']), s['technical'])
             for s in _rows('implementation_steps', 'implementation_id', 'technical')]
    texts += [(flows.get(s['workflow_id']), s['enrich']) for s in _rows('workflow_steps', 'workflow_id', 'enrich')]
    return [(project, (text or '').replace(' ', '')) for project, text in texts if project]


def upgrade() -> None:
    old = _rows('sequences', 'id', 'attributes', *AUDIT)
    setting = [s for s in _rows('settings', 'id', 'attributes', *AUDIT) if s['id'] == SETTING]
    texts = _texts() if old else []
    every = [p['id'] for p in _rows('projects', 'id')] if old else []
    new: dict = {}
    for row in old:
        written = {'{{seq:' + n + '}}' for n in (row['id'], json.dumps(row['id'])[1:-1])}
        using = {project for project, text in texts if any(w in text for w in written)}
        for project_id in using or every:
            key = (project_id, row['id'].casefold())
            value = max(_next(row['attributes']), new.get(key, {}).get('next_value', 0))
            new[key] = {'id': str(uuid.uuid4()), 'project_id': project_id, 'name': row['id'], 'name_key': key[1],
                        'next_value': value, **{k: row[k] for k in AUDIT}}
    for row in setting:
        new[None] = {'id': INSTALLATION, 'project_id': None, 'name': '', 'name_key': '',
                     'next_value': _next(row['attributes']), **{k: row[k] for k in AUDIT}}
    op.drop_table('sequences')
    table = op.create_table(
        'sequences',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('name_key', sa.Unicode(255), nullable=False),
        sa.Column('next_value', sa.BigInteger(), nullable=False, server_default='1'),
        sa.Column('step', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('format', sa.Unicode(255), nullable=False, server_default=''),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_sequences')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_sequences_project_id_projects')),
        sa.UniqueConstraint('project_id', 'name_key', name=op.f('uq_sequences_project_id_name_key')),
    )
    if new:
        op.bulk_insert(table, list(new.values()))
    settings = _table('settings', 'id')
    op.get_bind().execute(sa.delete(settings).where(settings.c.id == SETTING))


def downgrade() -> None:
    old = _rows('sequences', 'id', 'name', 'next_value', *AUDIT)
    op.drop_table('sequences')
    check = 'ISJSON(attributes, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid(attributes)'
    table = op.create_table(
        'sequences',
        sa.Column('id', sa.Unicode(255), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_sequences')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_sequences_project_id_projects')),
        sa.CheckConstraint(check, name=op.f('ck_sequences_attributes_json')),
    )
    op.create_index(op.f('ix_sequences_project_id'), 'sequences', ['project_id'])
    rows: dict = {}
    settings = []
    for r in sorted(old, key=lambda r: r['next_value']):   # one name of several projects keeps the furthest
        kept = {'attributes': json.dumps({'value': r['next_value'] - 1}), **{k: r[k] for k in AUDIT}}
        if r['id'] == INSTALLATION:
            settings.append({'id': SETTING, 'name': '', 'revision': 1, **kept})
        else:
            rows[r['name'].casefold()] = {'id': r['name'], **kept}
    if rows:
        op.bulk_insert(table, list(rows.values()))
    if settings:
        op.bulk_insert(_table('settings', 'id', 'name', 'attributes', 'revision', *AUDIT), settings)
