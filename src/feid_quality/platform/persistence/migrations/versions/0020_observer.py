"""The Observador's own tables (exploration, CR-16): a tap and an observed interface are entities, and the executions
it already learnt from are rows instead of a capped list in a setting.

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-30
"""
import json

from alembic import op
import sqlalchemy as sa

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None

AUDIT = ('revision', 'created_by', 'created_at', 'updated_by', 'updated_at')
LEARNT_SETTING = 'observed_run_ids'
IDENTITY = ('id', 'project_id', 'module', 'method', 'path_template', 'origin')


def _audit() -> list[sa.Column]:
    return [sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('created_by', sa.Unicode(36), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False)]


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def _project(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f(f'fk_{table}_project_id_projects'))


def _rows(table: str, *names: str) -> list[dict]:
    columns = [sa.column(n, sa.DateTime()) if n.endswith('_at') else sa.column(n) for n in names]
    query = sa.select(*columns).select_from(sa.table(table, *columns))
    if 'created_at' in names:
        query = query.order_by(sa.column('created_at'))
    return [dict(r) for r in op.get_bind().execute(query).mappings()]


def upgrade() -> None:
    old_taps = [r for r in _rows('taps', 'id', 'project_id', 'name', 'attributes', *AUDIT) if r['project_id']]
    old_interfaces = [r for r in _rows('observed_interfaces', 'id', 'project_id', 'attributes', *AUDIT) if r['project_id']]
    op.drop_table('taps')
    op.drop_table('observed_interfaces')
    taps = op.create_table(
        'taps',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('company', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('owner', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('listen_port', sa.Integer(), nullable=False),
        sa.Column('target', sa.Unicode(2000), nullable=False),
        sa.Column('test_item_id', sa.Unicode(36)),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_taps')),
        _project('taps'),
        sa.UniqueConstraint('listen_port', name=op.f('uq_taps_listen_port')),
    )
    op.create_index(op.f('ix_taps_project_id'), 'taps', ['project_id'])
    interfaces = op.create_table(
        'observed_interfaces',
        sa.Column('id', sa.Unicode(64), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('module', sa.Unicode(255), nullable=False),
        sa.Column('method', sa.Unicode(10), nullable=False),
        sa.Column('path_template', sa.UnicodeText(), nullable=False),
        sa.Column('origin', sa.Unicode(2000)),
        sa.Column('learnt', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_observed_interfaces')),
        _project('observed_interfaces'),
        _json('observed_interfaces', 'learnt'),
    )
    op.create_index(op.f('ix_observed_interfaces_project_id'), 'observed_interfaces', ['project_id'])
    executions = op.create_table(
        'observed_executions',
        sa.Column('execution_id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.PrimaryKeyConstraint('execution_id', name=op.f('pk_observed_executions')),
        _project('observed_executions'),
    )
    op.create_index(op.f('ix_observed_executions_project_id'), 'observed_executions', ['project_id'])

    ports, new = set(), []
    for row in old_taps:
        a = json.loads(row.pop('attributes') or '{}')
        port = int(a.get('listen_port') or 9101)
        while port in ports:
            port += 1
        ports.add(port)
        new.append({**row, 'company': a.get('company') or '', 'owner': a.get('owner') or '', 'listen_port': port,
                    'target': a.get('target') or '', 'test_item_id': a.get('module_id') or None})
    if new:
        op.bulk_insert(taps, new)
    new = []
    for row in old_interfaces:
        a = json.loads(row.pop('attributes') or '{}')
        new.append({**row, 'module': a.get('module') or '', 'method': a.get('method') or '',
                    'path_template': a.get('path_template') or '/', 'origin': a.get('origin'),
                    'learnt': json.dumps({k: v for k, v in a.items() if k not in IDENTITY}, ensure_ascii=False)})
    if new:
        op.bulk_insert(interfaces, new)
    learnt = next((json.loads(r['attributes'] or '{}').get('value') or [] for r in _rows('settings', 'id', 'attributes')
                   if r['id'] == LEARNT_SETTING), [])
    if learnt:
        wanted = set(learnt)
        op.bulk_insert(executions, [{'execution_id': r['id'], 'project_id': r['project_id']}
                                    for r in _rows('test_executions', 'id', 'project_id') if r['id'] in wanted])
        op.get_bind().execute(sa.delete(sa.table('settings', sa.column('id'))).where(sa.column('id') == LEARNT_SETTING))


def downgrade() -> None:
    old_taps = _rows('taps', 'id', 'project_id', 'name', 'company', 'owner', 'listen_port', 'target', 'test_item_id', *AUDIT)
    old_interfaces = _rows('observed_interfaces', *IDENTITY, 'learnt', *AUDIT)
    learnt = sorted(r['execution_id'] for r in _rows('observed_executions', 'execution_id'))
    for table in ('observed_executions', 'observed_interfaces', 'taps'):
        op.drop_table(table)
    made = {}
    for table in ('taps', 'observed_interfaces'):
        made[table] = op.create_table(
            table,
            sa.Column('id', sa.Unicode(255), nullable=False),
            sa.Column('project_id', sa.Unicode(36)),
            sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
            sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
            *_audit(),
            sa.PrimaryKeyConstraint('id', name=op.f(f'pk_{table}')),
            _project(table),
            _json(table, 'attributes'),
        )
        op.create_index(op.f(f'ix_{table}_project_id'), table, ['project_id'])
    keep = ('id', 'project_id', *AUDIT)
    if old_taps:
        op.bulk_insert(made['taps'], [{**{k: r[k] for k in keep}, 'name': r['name'], 'attributes': json.dumps({
            'company': r['company'], 'owner': r['owner'], 'listen_port': r['listen_port'], 'target': r['target'],
            'module_id': r['test_item_id']}, ensure_ascii=False)} for r in old_taps])
    if old_interfaces:
        op.bulk_insert(made['observed_interfaces'], [{**{k: r[k] for k in keep}, 'name': '', 'attributes': json.dumps({
            **json.loads(r['learnt']), 'module': r['module'], 'method': r['method'], 'path_template': r['path_template'],
            'origin': r['origin']}, ensure_ascii=False)} for r in old_interfaces])
    if learnt:
        now = sa.func.current_timestamp()
        columns = [sa.column(n) for n in ('id', 'name', 'attributes', 'revision', 'created_by', 'created_at', 'updated_by', 'updated_at')]
        op.get_bind().execute(sa.insert(sa.table('settings', *columns)).values(
            id=LEARNT_SETTING, name='', attributes=json.dumps({'value': learnt}), revision=1, created_by='feid-quality',
            created_at=now, updated_by='feid-quality', updated_at=now))
