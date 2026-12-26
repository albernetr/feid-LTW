"""A dataset is an entity of its own and each of its rows has its identity; a flow's draw refers to its dataset by id, not
by name (execution, CR-19).

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-30
"""
import json
import uuid

from alembic import op
import sqlalchemy as sa

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None

AUDIT = ('revision', 'created_by', 'created_at', 'updated_by', 'updated_at')


def _audit() -> list[sa.Column]:
    return [sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('created_by', sa.Unicode(36), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False)]


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON({column}, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def _rows(name: str, *columns: str) -> list[dict]:
    found = [sa.column(c, sa.DateTime()) if c.endswith('_at') else sa.column(c) for c in columns]
    return [dict(r) for r in op.get_bind().execute(sa.select(*found).select_from(sa.table(name, *found))).mappings()]


def _text(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _draws(change) -> None:
    """Rewrites the draws of every flow: `change(project_id, draw)` answers the new one, or None to leave it out."""
    flows = sa.table('test_workflows', sa.column('id'), sa.column('draws'))
    for flow in _rows('test_workflows', 'id', 'project_id', 'draws'):
        draws = json.loads(flow['draws'] or '[]')
        if draws:
            kept = [d for d in (change(flow['project_id'], d) for d in draws) if d]
            op.get_bind().execute(sa.update(flows).where(flows.c.id == flow['id']).values(draws=_text(kept)))


def upgrade() -> None:
    old = [r for r in sorted(_rows('datasets', 'id', 'project_id', 'name', 'attributes', *AUDIT),
                             key=lambda r: r['created_at']) if r['project_id']]
    op.drop_table('datasets')
    datasets = op.create_table(
        'datasets',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('name_key', sa.Unicode(255), nullable=False),
        sa.Column('columns', sa.UnicodeText(), nullable=False),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_datasets')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_datasets_project_id_projects')),
        sa.UniqueConstraint('project_id', 'name_key', name=op.f('uq_datasets_project_id_name_key')),
        _json('datasets', 'columns'),
    )
    rows = op.create_table(
        'dataset_rows',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('dataset_id', sa.Unicode(36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('data', sa.UnicodeText(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_dataset_rows')),
        sa.ForeignKeyConstraint(['dataset_id'], ['datasets.id'], ondelete='CASCADE',
                                name=op.f('fk_dataset_rows_dataset_id_datasets')),
        _json('dataset_rows', 'data'),
    )
    op.create_index(op.f('ix_dataset_rows_dataset_id_position'), 'dataset_rows', ['dataset_id', 'position'])
    ids: dict = {}
    for item in old:
        attributes = json.loads(item.pop('attributes') or '{}')
        columns = [c for c in dict.fromkeys(str(c).strip() for c in attributes.get('columns') or []) if c]
        held = [{c: str(v) if (v := r.get(c)) is not None else '' for c in columns} for r in attributes.get('rows') or []]
        held = [r for r in held if any(v.strip() for v in r.values())]
        if not columns or not held:   # it never could be used
            continue
        base = name = (item['name'] or '').strip().replace('{', '').replace('}', '') or 'Conjunto'
        n = 1
        while (item['project_id'], name.casefold()) in ids:
            n += 1
            name = f'{base[:245]} ({n})'
        ids[(item['project_id'], name.casefold())] = item['id']
        op.bulk_insert(datasets, [{**item, 'name': name, 'name_key': name.casefold(), 'columns': _text(columns)}])
        op.bulk_insert(rows, [{'id': str(uuid.uuid4()), 'dataset_id': item['id'], 'position': i, 'data': _text(r)}
                              for i, r in enumerate(held)])

    def by_id(project_id: str, draw: dict) -> dict | None:
        found = ids.get((project_id, str(draw.get('dataset') or '').strip().casefold()))
        return {'alias': draw['alias'], 'dataset_id': found} if found else None
    _draws(by_id)


def downgrade() -> None:
    old = _rows('datasets', 'id', 'project_id', 'name', 'columns', *AUDIT)
    held = sorted(_rows('dataset_rows', 'dataset_id', 'position', 'data'), key=lambda r: r['position'])
    op.drop_table('dataset_rows')
    op.drop_table('datasets')
    table = op.create_table(
        'datasets',
        sa.Column('id', sa.Unicode(255), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_datasets')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_datasets_project_id_projects')),
        _json('datasets', 'attributes'),
    )
    op.create_index(op.f('ix_datasets_project_id'), 'datasets', ['project_id'])
    for item in old:
        columns = json.loads(item.pop('columns'))
        rows = [json.loads(r['data']) for r in held if r['dataset_id'] == item['id']]
        op.bulk_insert(table, [{**item, 'attributes': _text({'columns': columns, 'rows': rows})}])
    names = {item['id']: item['name'] for item in old}

    def by_name(_project_id: str, draw: dict) -> dict | None:
        name = names.get(draw.get('dataset_id'))
        return {'alias': draw['alias'], 'dataset': name} if name else None
    _draws(by_name)
