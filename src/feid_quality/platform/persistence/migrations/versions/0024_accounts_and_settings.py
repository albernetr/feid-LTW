"""The people who sign in and the settings of the installation, with their own columns (governance, CR-27). The active
project, which was one for everybody, becomes one per person.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-01
"""
import json

from alembic import op
import sqlalchemy as sa

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None

AUDIT = ('created_by', 'created_at', 'updated_by', 'updated_at')
ACTIVE, LOCAL = 'active_project_id', 'v1-local'


def _table(name: str, *columns: str):
    return sa.table(name, *(sa.column(c, sa.DateTime()) if c.endswith('_at') else sa.column(c) for c in columns))


def _rows(name: str, *columns: str) -> list[dict]:
    found = _table(name, *columns)
    return [dict(r) for r in op.get_bind().execute(sa.select(*found.columns)).mappings()]


def _json(table: str, column: str, null: bool = False) -> sa.CheckConstraint:
    check = f'ISJSON("{column}", VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(f'{column} IS NULL OR {check}' if null else check, name=op.f(f'ck_{table}_{column}_json'))


def _who() -> list[sa.Column]:
    return [sa.Column('created_by', sa.Unicode(36), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False), sa.Column('updated_at', sa.DateTime(), nullable=False)]


def _key(text) -> str:
    return str(text or '').strip().casefold()


def _accounts(rows: list[dict]) -> list[dict]:
    found, emails, users = [], set(), set()
    for row in sorted(rows, key=lambda r: r['created_at']):
        a = json.loads(row['attributes'] or '{}')
        email = str(a.get('email') or '').strip()[:255]
        if not email or _key(email) in emails:      # nobody is left out: it can be corrected in Usuarios
            email = f'{row["id"]}@sin-correo.local'
        windows = str(a.get('windows_username') or '').strip()[:255] if a.get('auth_method') == 'windows' else ''
        if _key(windows) in users:
            windows = ''
        emails.add(_key(email))
        users.add(_key(windows))
        found.append({'id': row['id'], 'first_name': (str(a.get('first_name') or '').strip() or email)[:100],
                      'last_name': (str(a.get('last_name') or '').strip() or '-')[:100], 'email': email, 'email_key': _key(email),
                      'sign_in': 'WINDOWS' if windows else 'PASSWORD', 'password_hash': a.get('password_hash') if not windows else None,
                      'windows_username': windows or None, 'windows_key': _key(windows) or None, 'revision': row['revision'],
                      **{k: row[k] for k in AUDIT}})
    return found


def upgrade() -> None:
    accounts = _accounts(_rows('user_accounts', 'id', 'attributes', 'revision', *AUDIT))
    settings = _rows('settings', 'id', 'attributes', 'updated_by', 'updated_at')
    op.drop_table('user_accounts')
    op.drop_table('settings')
    kept = op.create_table(
        'user_accounts',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('first_name', sa.Unicode(100), nullable=False),
        sa.Column('last_name', sa.Unicode(100), nullable=False),
        sa.Column('email', sa.Unicode(255), nullable=False),
        sa.Column('email_key', sa.Unicode(255), nullable=False),
        sa.Column('sign_in', sa.Unicode(32), nullable=False),
        sa.Column('password_hash', sa.Unicode(255)),
        sa.Column('windows_username', sa.Unicode(255)),
        sa.Column('windows_key', sa.Unicode(255)),
        sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
        *_who(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_user_accounts')),
        sa.UniqueConstraint('email_key', name=op.f('uq_user_accounts_email_key')),
        sa.CheckConstraint("sign_in IN ('PASSWORD', 'WINDOWS')", name=op.f('ck_user_accounts_sign_in_enum')),
    )
    there = sa.text('windows_key IS NOT NULL')
    op.create_index(op.f('ix_user_accounts_windows_key'), 'user_accounts', ['windows_key'], unique=True, sqlite_where=there,
                    mssql_where=there)
    values = op.create_table(
        'settings',
        sa.Column('id', sa.Unicode(255), nullable=False),
        sa.Column('value', sa.UnicodeText()),
        sa.Column('updated_by', sa.Unicode(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_settings')),
        _json('settings', 'value', null=True),
    )
    rows = []
    for s in settings:
        value = json.loads(s['attributes'] or '{}').get('value')
        names = [f'{ACTIVE}:{person}' for person in (LOCAL, *(a['id'] for a in accounts))] if s['id'] == ACTIVE else [s['id']]
        rows += [{'id': name, 'value': json.dumps(value, ensure_ascii=False, sort_keys=True), 'updated_by': s['updated_by'],
                  'updated_at': s['updated_at']} for name in names if value is not None]
    if accounts:
        op.bulk_insert(kept, accounts)
    if rows:
        op.bulk_insert(values, rows)


def _generic(name: str) -> sa.Table:
    found = op.create_table(
        name,
        sa.Column('id', sa.Unicode(255), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
        *_who(),
        sa.PrimaryKeyConstraint('id', name=op.f(f'pk_{name}')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f(f'fk_{name}_project_id_projects')),
        _json(name, 'attributes'),
    )
    op.create_index(op.f(f'ix_{name}_project_id'), name, ['project_id'])
    return found


def downgrade() -> None:
    accounts = _rows('user_accounts', 'id', 'first_name', 'last_name', 'email', 'sign_in', 'password_hash', 'windows_username',
                     'revision', *AUDIT)
    settings = _rows('settings', 'id', 'value', 'updated_by', 'updated_at')
    op.drop_table('user_accounts')
    op.drop_table('settings')
    kept, values = _generic('user_accounts'), _generic('settings')
    for a in accounts:
        windows = a['sign_in'] == 'WINDOWS'
        attributes = {'first_name': a['first_name'], 'last_name': a['last_name'], 'email': a['email'],
                      'auth_method': 'windows' if windows else 'password', 'created_at': a['created_at'].isoformat(),
                      **({'windows_username': a['windows_username']} if windows else {'password_hash': a['password_hash']})}
        op.bulk_insert(kept, [{'id': a['id'], 'attributes': json.dumps(attributes, ensure_ascii=False), 'revision': a['revision'],
                               **{k: a[k] for k in AUDIT}}])
    shared = sorted((s for s in settings if s['id'].startswith(f'{ACTIVE}:')), key=lambda s: s['updated_at'])[-1:]
    for s in [*(s for s in settings if not s['id'].startswith(f'{ACTIVE}:')), *({**s, 'id': ACTIVE} for s in shared)]:
        op.bulk_insert(values, [{'id': s['id'], 'attributes': json.dumps({'value': json.loads(s['value'] or 'null')}), 'revision': 1,
                                 'created_by': s['updated_by'], 'created_at': s['updated_at'], 'updated_by': s['updated_by'],
                                 'updated_at': s['updated_at']}])
