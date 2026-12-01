"""The map of a bot's paths with its own columns and a row per turn (exploration), and the threads of the AI assistant, which
were files of the data folder (governance, CR-29).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-01
"""
import json
import uuid

from alembic import op
import sqlalchemy as sa

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None

AUDIT = ('created_by', 'created_at', 'updated_by', 'updated_at')
SUBJECTS = "'REQUIREMENT', 'TEST_SPECIFICATION', 'TEST_IMPLEMENTATION'"


def _rows(name: str, *columns: str) -> list[dict]:
    found = sa.table(name, *(sa.column(c, sa.DateTime()) if c.endswith('_at') else sa.column(c) for c in columns))
    return [dict(r) for r in op.get_bind().execute(sa.select(*found.columns)).mappings()]


def _json(table: str, column: str) -> sa.CheckConstraint:
    check = f'ISJSON("{column}", VALUE) = 1' if op.get_bind().dialect.name == 'mssql' else f'json_valid({column})'
    return sa.CheckConstraint(check, name=op.f(f'ck_{table}_{column}_json'))


def _who() -> list[sa.Column]:
    return [sa.Column('created_by', sa.Unicode(36), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.Unicode(36), nullable=False), sa.Column('updated_at', sa.DateTime(), nullable=False)]


def _nodes(exploration_id: str, root: dict) -> list[dict]:
    found, waiting = [], [(None, root)]
    while waiting:
        parent, tree = waiting.pop(0)
        for position, child in enumerate(tree.get('children') or []):
            node = {'id': str(uuid.uuid4()), 'exploration_id': exploration_id, 'parent_id': parent, 'position': position,
                    'message': child.get('message') or '', 'chosen_option': child.get('option'),
                    'bot_reply': child.get('bot_reply') or '',
                    'options_offered': json.dumps(child.get('options_offered') or [], ensure_ascii=False),
                    'workflow_id': child.get('suite_id')}
            found.append(node)
            waiting.append((node['id'], child))
    return found


def upgrade() -> None:
    there = {r['id'] for r in _rows('test_implementations', 'id')}
    explorations, nodes, taken = [], [], set()
    for row in sorted(_rows('conversation_explorations', 'id', 'project_id', 'attributes', 'revision', *AUDIT),
                      key=lambda r: r['created_at'], reverse=True):
        a = json.loads(row['attributes'] or '{}')
        conversation = a.get('case_id')
        if conversation not in there or conversation in taken or not row['project_id']:     # its conversation is gone
            continue
        taken.add(conversation)
        explorations.append({'id': row['id'], 'project_id': row['project_id'], 'implementation_id': conversation,
                             'instructions': a.get('instructions') or '', 'revision': row['revision'],
                             'data_goals': json.dumps(a.get('data_goals') or [], ensure_ascii=False), **{k: row[k] for k in AUDIT}})
        nodes += _nodes(row['id'], a.get('root') or {})
    op.drop_table('conversation_explorations')
    kept = op.create_table(
        'conversation_explorations',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('implementation_id', sa.Unicode(36), nullable=False),
        sa.Column('instructions', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('data_goals', sa.UnicodeText(), nullable=False, server_default='[]'),
        sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
        *_who(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_conversation_explorations')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_conversation_explorations_project_id_projects')),
        sa.UniqueConstraint('implementation_id', name=op.f('uq_conversation_explorations_implementation_id')),
        _json('conversation_explorations', 'data_goals'),
    )
    op.create_index(op.f('ix_conversation_explorations_project_id'), 'conversation_explorations', ['project_id'])
    turns = op.create_table(
        'conversation_nodes',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('exploration_id', sa.Unicode(36), nullable=False),
        sa.Column('parent_id', sa.Unicode(36)),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('message', sa.UnicodeText(), nullable=False),
        sa.Column('chosen_option', sa.UnicodeText()),
        sa.Column('bot_reply', sa.UnicodeText(), nullable=False, server_default=''),
        sa.Column('options_offered', sa.UnicodeText(), nullable=False, server_default='[]'),
        sa.Column('workflow_id', sa.Unicode(36)),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_conversation_nodes')),
        sa.ForeignKeyConstraint(['exploration_id'], ['conversation_explorations.id'], ondelete='CASCADE',
                                name=op.f('fk_conversation_nodes_exploration_id_conversation_explorations')),
        _json('conversation_nodes', 'options_offered'),
    )
    op.create_index(op.f('ix_conversation_nodes_exploration_id'), 'conversation_nodes', ['exploration_id'])
    if explorations:
        op.bulk_insert(kept, explorations)
    if nodes:
        op.bulk_insert(turns, nodes)
    op.create_table(
        'assistant_threads',
        sa.Column('id', sa.Unicode(36), nullable=False),
        sa.Column('owner_id', sa.Unicode(36), nullable=False),
        sa.Column('project_id', sa.Unicode(36), nullable=False),
        sa.Column('subject_type', sa.Unicode(32), nullable=False),
        sa.Column('subject_id', sa.Unicode(36), nullable=False),
        sa.Column('remembers', sa.Boolean(), nullable=False, server_default='1'),
        sa.Column('turns', sa.UnicodeText(), nullable=False, server_default='[]'),
        sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_assistant_threads')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_assistant_threads_project_id_projects')),
        sa.UniqueConstraint('owner_id', 'subject_type', 'subject_id', name=op.f('uq_assistant_threads_owner_id_subject_type_subject_id')),
        sa.CheckConstraint(f'subject_type IN ({SUBJECTS})', name=op.f('ck_assistant_threads_subject_type_enum')),
        _json('assistant_threads', 'turns'),
    )
    op.create_index(op.f('ix_assistant_threads_project_id'), 'assistant_threads', ['project_id'])
    op.create_index(op.f('ix_assistant_threads_subject_type_subject_id'), 'assistant_threads', ['subject_type', 'subject_id'])


def downgrade() -> None:
    explorations = _rows('conversation_explorations', 'id', 'project_id', 'implementation_id', 'instructions', 'data_goals',
                         'revision', *AUDIT)
    nodes = _rows('conversation_nodes', 'id', 'exploration_id', 'parent_id', 'position', 'message', 'chosen_option', 'bot_reply',
                  'options_offered', 'workflow_id')
    op.drop_table('assistant_threads')
    op.drop_table('conversation_nodes')
    op.drop_table('conversation_explorations')

    def children(exploration_id: str, parent_id: str | None) -> list[dict]:
        own = sorted((n for n in nodes if n['exploration_id'] == exploration_id and n['parent_id'] == parent_id),
                     key=lambda n: n['position'])
        return [{'message': n['message'], 'option': n['chosen_option'], 'bot_reply': n['bot_reply'],
                 'options_offered': json.loads(n['options_offered']), 'suite_id': n['workflow_id'],
                 'children': children(exploration_id, n['id'])} for n in own]

    old = op.create_table(
        'conversation_explorations',
        sa.Column('id', sa.Unicode(255), nullable=False),
        sa.Column('project_id', sa.Unicode(36)),
        sa.Column('name', sa.Unicode(255), nullable=False, server_default=''),
        sa.Column('attributes', sa.UnicodeText(), nullable=False, server_default='{}'),
        sa.Column('revision', sa.Integer(), nullable=False, server_default='1'),
        *_who(),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_conversation_explorations')),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_conversation_explorations_project_id_projects')),
        _json('conversation_explorations', 'attributes'),
    )
    op.create_index(op.f('ix_conversation_explorations_project_id'), 'conversation_explorations', ['project_id'])
    for row in explorations:
        root = {'message': None, 'option': None, 'bot_reply': None, 'options_offered': [], 'suite_id': None,
                'children': children(row['id'], None)}
        op.bulk_insert(old, [{'id': row['id'], 'project_id': row['project_id'], 'name': 'Árbol de exploración',
                              'attributes': json.dumps({'case_id': row['implementation_id'], 'instructions': row['instructions'],
                                                        'data_goals': json.loads(row['data_goals']), 'root': root},
                                                       ensure_ascii=False),
                              'revision': row['revision'], **{k: row[k] for k in AUDIT}}])
