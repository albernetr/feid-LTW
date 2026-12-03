"""A requirement as one flat record (CR-8): the built-in fields by name and the rest of its schema in `custom_fields` —
what a document template, a report or an export reads."""
from __future__ import annotations

PROCESS_FIELDS = ('definition_of_ready', 'definition_of_done', 'story_points', 'assigned_to')
BUILTIN_KEYS = ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions', 'risks', 'out_of_scope', 'source',
                *PROCESS_FIELDS)
STATUS_WORDS = {'DRAFT': 'draft', 'IN_REVIEW': 'draft', 'APPROVED': 'ready', 'ACTIVE': 'done'}


def record(r: dict) -> dict:
    """`r`: the requirement's data (as its capability answers it)."""
    attributes = dict(r['attributes'])
    attributes.pop('legacy', None)
    process = {key: attributes.get(key) for key in PROCESS_FIELDS}
    custom = {k: v for k, v in attributes.items() if k not in BUILTIN_KEYS}
    story = {'id': r['id'], 'project_id': r['project_id'], 'title': r['title'], 'content': r['description'],
             'priority': r['priority'].lower(), 'status': STATUS_WORDS.get(r['lifecycle_status'], r['lifecycle_status'].lower()),
             'lifecycle_status': r['lifecycle_status'],
             'version': r['version'], 'source': attributes.get('source') or 'manual',
             'input_template_id': r['schema_ref'], 'custom_fields': custom,
             'definition_of_ready': process['definition_of_ready'] or [], 'definition_of_done': process['definition_of_done'] or [],
             'story_points': process['story_points'], 'depends_on': list(r['depends_on']),
             'feature_id': r['feature_id'], 'assigned_to': process['assigned_to'] or None,
             'created_at': str(r['created_at']), 'updated_at': str(r['updated_at'])}
    for key in ('as_a', 'i_want', 'so_that', 'business_rules', 'assumptions', 'risks', 'out_of_scope'):
        story[key] = attributes.get(key) or ''
    story['criteria'] = []
    for c in r['criteria']:
        attrs = c['attributes'] or {}
        criterion = {'id': c['id'], 'text': c['text'], 'given': attrs.get('given', ''), 'when': attrs.get('when', ''),
                     'then': attrs.get('then', ''), 'status': (attrs.get('legacy') or {}).get('status', 'pending')}
        if c.get('code'):
            criterion['code'] = c['code']
        story['criteria'].append(criterion)
    if r.get('code'):
        story['code'] = r['code']
    return story


def data_of(requirement, depends_on) -> dict:
    """What `record` takes, of a Requirement."""
    r = requirement
    return {'id': r.id, 'project_id': r.project_id, 'code': r.code, 'title': r.title, 'description': r.description,
            'lifecycle_status': r.lifecycle_status.value, 'version': r.version, 'priority': r.priority.value,
            'feature_id': r.feature_id, 'attributes': r.attributes, 'depends_on': list(depends_on),
            'schema_ref': r.schema_ref,
            'criteria': [{'id': c.id, 'code': c.code, 'text': c.text, 'attributes': c.attributes} for c in r.criteria],
            'created_at': r.created_at.isoformat(), 'updated_at': r.updated_at.isoformat()}
