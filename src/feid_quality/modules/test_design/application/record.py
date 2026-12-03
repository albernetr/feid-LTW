"""A test specification as one flat record (CR-8): its fields, and how each step is carried out when its
implementation is known — what a document template, a report or an export reads."""
from __future__ import annotations

import copy

STATUS_WORDS = {'DRAFT': 'draft', 'IN_REVIEW': 'draft', 'APPROVED': 'ready', 'ACTIVE': 'ready',
                'DEPRECATED': 'draft', 'ARCHIVED': 'draft'}
KIND_WORDS = {'HTTP': 'api', 'UI': 'ui', 'CONVERSATION': 'chat', 'MANUAL': 'manual'}


def how_of(implementation: dict | None, linked_case_id: str | None = None) -> dict:
    """The specification's own implementation ({steps: [{test_step_id, kind, technical}]} or None) and the standalone
    one that implements it, if any: {linked_case_id, steps: {test step id: {type, technical}}}."""
    if implementation is None:
        return {'linked_case_id': linked_case_id, 'steps': {}}
    return {'linked_case_id': linked_case_id,
            'steps': {s['test_step_id']: {'type': KIND_WORDS.get(s['kind'], 'manual'), 'technical': s['technical']}
                      for s in implementation.get('steps') or []}}


def record(s: dict, how: dict | None = None) -> dict:
    """`s`: the specification's data (as its capability answers it); `how`: see `how_of`."""
    how = how or {'linked_case_id': None, 'steps': {}}
    attributes = dict(s['attributes'])
    attributes.pop('legacy', None)
    linked = how.get('linked_case_id')
    steps = []
    for step in s['steps']:
        step_how = (how.get('steps') or {}).get(step['id']) or {}
        steps.append({'id': step['id'], 'action': step['action'], 'expected': step['expected'],
                      'type': step_how.get('type') or 'manual', 'data': dict(step['data']),
                      'mapping': dict(step['mapping']), 'technical': copy.deepcopy(step_how.get('technical') or {})})
    spec = {'id': s['id'], 'project_id': s['project_id'], 'title': s['title'], 'preconditions': s['preconditions'],
            'steps': steps, 'priority': s['priority'].lower(), 'type': s['test_type'].lower(),
            'status': 'automated' if linked else STATUS_WORDS.get(s['lifecycle_status'], 'draft'),
            'lifecycle_status': s['lifecycle_status'],
            'lifecycle_status': s['lifecycle_status'], 'version': s['version'],
            'source': (s.get('source') or 'MANUAL').lower(), 'custom_fields': attributes,
            'input_template_id': s['schema_ref'], 'criteria_ids': list(s['criterion_ids']),
            'story_id': s['requirement_id'], 'feature_id': s['feature_id'], 'linked_case_id': linked,
            'created_at': str(s['created_at']), 'updated_at': str(s['updated_at'])}
    if s.get('code'):
        spec['code'] = s['code']
    return spec


def data_of(specification, requirement_id: str | None, criterion_ids) -> dict:
    """What `record` takes, of a TestSpecification and what it verifies."""
    s = specification
    return {'id': s.id, 'project_id': s.project_id, 'code': s.code, 'title': s.title, 'preconditions': s.preconditions,
            'lifecycle_status': s.lifecycle_status.value, 'version': s.version, 'priority': s.priority.value,
            'test_type': s.test_type.value, 'feature_id': s.feature_id, 'schema_ref': s.schema_ref,
            'attributes': s.attributes, 'steps': [st.snapshot() for st in s.steps], 'source': s.source.value,
            'requirement_id': requirement_id, 'criterion_ids': list(criterion_ids),
            'created_at': s.created_at.isoformat(), 'updated_at': s.updated_at.isoformat()}
