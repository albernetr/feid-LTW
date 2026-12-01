"""A feature is an entity of its own: description and external reference as columns, its name unique in the project
(projects, CR-12).

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-30
"""
import json

from alembic import op
import sqlalchemy as sa

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

AUDIT = ('revision', 'created_by', 'created_at', 'updated_by', 'updated_at')


def _audit() -> list[sa.Column]:
    return [sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('created_by', sa.Unicode(36), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False)]


def _rows(*names: str) -> list[dict]:
    columns = [sa.column(n, sa.DateTime()) if n.endswith('_at') else sa.column(n) for n in names]
    query = sa.select(*columns).select_from(sa.table('features', *columns)).order_by(sa.column('created_at'))
    return [dict(r) for r in op.get_bind().execute(query).mappings()]


def _drop() -> None:
    op.drop_table('features')


def upgrade() -> None:
    old = _rows('id', 'project_id', 'name', 'attributes', *AUDIT)
    _drop()
    table = op.create_table(
        'features',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('name', sa.Unicode(255), nullable=False),
        sa.Column('name_key', sa.Unicode(255), nullable=False),
        sa.Column('description', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('external_ref', sa.Unicode(255), nullable=False, server_default=''),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_features')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_features_project_id_projects')),
        sa.UniqueConstraint('project_id', 'name_key', name=op.f('uq_features_project_id_name_key')),
    )
    taken, new = set(), []
    for row in old:
        if not row['project_id']:
            continue
        attributes = json.loads(row.pop('attributes') or '{}')
        base = name = (row['name'] or '').strip() or 'Funcionalidad'
        n = 1
        while (row['project_id'], name.casefold()) in taken:
            n += 1
            name = f'{base[:245]} ({n})'
        taken.add((row['project_id'], name.casefold()))
        new.append({**row, 'name': name, 'name_key': name.casefold(),
                    'description': str(attributes.get('description') or ''),
                    'external_ref': str(attributes.get('external_ref') or '')[:255]})
    if new:
        op.bulk_insert(table, new)


def downgrade() -> None:
    old = _rows('id', 'project_id', 'name', 'description', 'external_ref', *AUDIT)
    _drop()
    check = 'ISJSON(attributes, VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else 'json_valid(attributes)'
    table = op.create_table(
        'features',
        sa.Column('id', sa.Unicode(255), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        *_audit(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_features')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_features_project_id_projects')),
        sa.CheckConstraint(check, name=op.f('ck_features_attributes_json')),
    )
    op.create_index(op.f('ix_features_project_id'), 'features', ['project_id'])
    if old:
        op.bulk_insert(table, [{**{k: v for k, v in r.items() if k not in ('description', 'external_ref')},
                                'attributes': json.dumps({'description': r['description'],
                                                          'external_ref': r['external_ref']})} for r in old])
