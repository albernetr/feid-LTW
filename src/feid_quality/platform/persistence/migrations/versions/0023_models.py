"""An AI model is a connector of kind MODEL, authorized by the installation's policy like any other; the one in use is a
reference to it, not a copy of its connection (governance, CR-25).

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-30
"""
import json
import uuid
from urllib.parse import urlsplit

from alembic import op
import sqlalchemy as sa

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None

AUDIT = ('created_by', 'created_at', 'updated_by', 'updated_at')
LOCAL = {'localhost', '127.0.0.1', '::1', 'host.docker.internal', 'host.containers.internal'}
OLD_CONNECTION, OLD_ACTIVE, ACTIVE = 'llm_config', 'llm_active_profile', 'active_model'
OLD_KEY = 'LTW_LLM_API_KEY'
SETTINGS = ('protocol', 'model', 'auth', 'timeout')


def _table(name: str, *columns: str):
    return sa.table(name, *(sa.column(c, sa.DateTime()) if c.endswith('_at') else sa.column(c) for c in columns))


def _rows(name: str, *columns: str) -> list[dict]:
    found = _table(name, *columns)
    return [dict(r) for r in op.get_bind().execute(sa.select(*found.columns)).mappings()]


_CONNECTORS = _table('connectors', 'id', 'kind', 'provider', 'name', 'endpoint', 'secret_ref', 'settings', 'is_local', *AUDIT)
_POLICIES = _table('connectivity_policies', 'id', 'scope', 'connector_id', 'allowed', 'data_policy', 'settings', 'updated_by',
                   'updated_at')


def _is_local(url: str) -> bool:
    host = (urlsplit(url).hostname or '').lower()
    return host in LOCAL or host.endswith('.localhost')


def _add(model_id: str, name: str, config: dict, secret_ref: str, audit: dict) -> None:
    url = (config.get('base_url') or '').strip().rstrip('/')
    protocol, auth, timeout = config.get('protocol'), config.get('auth'), config.get('timeout')
    settings = {'protocol': protocol if protocol in ('openai', 'anthropic') else 'openai', 'model': config['model'].strip(),
                'auth': auth if auth in ('none', 'bearer', 'api-key', 'x-api-key') else 'none',
                'timeout': min(600.0, max(5.0, float(timeout))) if isinstance(timeout, (int, float)) else 120.0}
    op.get_bind().execute(sa.insert(_CONNECTORS).values(
        id=model_id, kind='MODEL', provider=config.get('preset') or 'custom', name=(name.strip() or config['model'].strip())[:250], endpoint=url[:500],
        secret_ref=secret_ref, settings=json.dumps(settings), is_local=_is_local(url), **audit))
    op.get_bind().execute(sa.insert(_POLICIES).values(
        id=str(uuid.uuid4()), scope='INSTALLATION', connector_id=model_id, allowed=bool(config.get('allow_cloud')),
        data_policy=json.dumps({'allowed_data': []}), settings='{}', updated_by=audit['updated_by'],
        updated_at=audit['updated_at']))


def _usable(config: dict) -> bool:
    return bool(str(config.get('base_url') or '').strip() and str(config.get('model') or '').strip())


def upgrade() -> None:
    profiles = {}
    for row in _rows('model_profiles', 'id', 'name', 'attributes', *AUDIT):
        config = json.loads(row['attributes'] or '{}')
        if _usable(config):
            profiles[row['id']] = config
            _add(row['id'], row['name'], config, f'LTW_LLM_PROFILE_{row["id"]}', {k: row[k] for k in AUDIT})
    settings = {r['id']: r for r in _rows('settings', 'id', 'attributes', *AUDIT) if r['id'] in (OLD_CONNECTION, OLD_ACTIVE)}

    def value(name: str):
        return json.loads(settings[name]['attributes'] or '{}').get('value') if name in settings else None
    active, connection = value(OLD_ACTIVE), value(OLD_CONNECTION) or {}
    if active not in profiles:
        active = None
        if _usable(connection):     # a connection that was never registered
            active = str(uuid.uuid4())
            _add(active, str(connection['model']), connection, OLD_KEY, {k: settings[OLD_CONNECTION][k] for k in AUDIT})
    table = _table('settings', 'id', 'name', 'attributes', 'revision', *AUDIT)
    op.get_bind().execute(sa.delete(table).where(table.c.id.in_([OLD_CONNECTION, OLD_ACTIVE])))
    if active:
        audit = settings.get(OLD_ACTIVE) or settings[OLD_CONNECTION]
        op.get_bind().execute(sa.insert(table).values(id=ACTIVE, name='', attributes=json.dumps({'value': active}), revision=1,
                                                      **{k: audit[k] for k in AUDIT}))
    op.drop_table('model_profiles')


def downgrade() -> None:
    bind = op.get_bind()
    check = 'ISJSON(attributes, VALUE) = 1' if bind.dialect.name == 'mssql' else 'json_valid(attributes)'
    profiles = op.create_table(
        'model_profiles',
        sa.Column('id', sa.Unicode(255), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_by', sa.Unicode(36), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_model_profiles')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_model_profiles_project_id_projects')),
        sa.CheckConstraint(check, name=op.f('ck_model_profiles_attributes_json')),
    )
    op.create_index(op.f('ix_model_profiles_project_id'), 'model_profiles', ['project_id'])
    allowed = {p['connector_id']: bool(p['allowed']) for p in _rows('connectivity_policies', 'connector_id', 'allowed', 'scope')
               if p['scope'] == 'INSTALLATION'}
    configs = {}
    for row in _rows('connectors', 'id', 'kind', 'provider', 'name', 'endpoint', 'settings', *AUDIT):
        if row['kind'] != 'MODEL':
            continue
        settings = json.loads(row['settings'] or '{}')
        configs[row['id']] = {'preset': row['provider'], 'base_url': row['endpoint'] or '', 'allow_cloud': allowed.get(row['id'], False),
                              **{k: settings.get(k) for k in SETTINGS}}
        op.bulk_insert(profiles, [{'id': row['id'], 'name': row['name'], 'attributes': json.dumps(configs[row['id']]),
                                   'revision': 1, **{k: row[k] for k in AUDIT}}])
        bind.execute(sa.delete(_POLICIES).where(_POLICIES.c.connector_id == row['id']))
        bind.execute(sa.delete(_CONNECTORS).where(_CONNECTORS.c.id == row['id']))
    table = _table('settings', 'id', 'name', 'attributes', 'revision', *AUDIT)
    for row in _rows('settings', 'id', 'attributes', *AUDIT):
        if row['id'] == ACTIVE:
            active = json.loads(row['attributes'] or '{}').get('value')
            bind.execute(sa.delete(table).where(table.c.id == ACTIVE))
            audit = {k: row[k] for k in AUDIT}
            for name, held in ((OLD_ACTIVE, active), (OLD_CONNECTION, configs.get(active))):
                if held:
                    bind.execute(sa.insert(table).values(id=name, name='', attributes=json.dumps({'value': held}), revision=1, **audit))
