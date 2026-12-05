"""A standalone implementation as one flat description of the test (CR-3): what it is called, what it sends or does,
what it checks, where it runs and its tags. It is what an execution keeps as its effective configuration, and what
the failure brief reads (method, path, rules, notes, code hints)."""
from __future__ import annotations

import copy
import datetime as dt

from ..domain.implementation import TestImplementation


def data_of(i: TestImplementation) -> dict:
    return {'id': i.id, 'project_id': i.project_id, 'title': i.title, 'kind': i.kind.value,
            'environment_id': i.environment_id, 'tags': list(i.tags), 'settings': i.settings,
            'attributes': i.attributes, 'steps': [s.snapshot() for s in i.steps], 'updated_at': i.updated_at}


def case_of(data: dict) -> dict:
    """`data`: the implementation as `data_of` (or a capability's output) answers it."""
    case = copy.deepcopy(data['attributes'] or {})
    case.update(id=data['id'], project_id=data['project_id'], name=data['title'])
    if data['kind'] == 'UI':
        case.update(type='ui', steps=[copy.deepcopy(s['technical']) for s in data['steps']],
                    **copy.deepcopy(data['settings']))
    else:
        technical = copy.deepcopy(data['steps'][0]['technical']) if data['steps'] else {}
        case.update(type='api', method=technical.get('method', 'GET'), path=technical.get('path', ''),
                    headers=technical.get('headers') or {}, query=technical.get('query') or {},
                    variables=technical.get('variables') or {}, body=technical.get('body'),
                    assertions=technical.get('assertions') or [], extract=technical.get('extract') or [])
        if 'timeout' in technical:
            case['timeout'] = technical['timeout']
        if technical.get('follow_redirects'):
            case['follow_redirects'] = True
        if technical.get('descriptions'):
            case['descriptions'] = technical['descriptions']
        if technical.get('disabled'):
            case['disabled'] = technical['disabled']
        if technical.get('path_params'):
            case['path_params'] = technical['path_params']
        if technical.get('verify_tls') is False:
            case['verify_tls'] = False
        if technical.get('body_mode'):
            case['body_mode'] = technical['body_mode']
        if technical.get('auth'):
            case['auth'] = technical['auth']
        if technical.get('chat'):
            case['chat'] = technical['chat']
    updated = data['updated_at']
    if isinstance(updated, str):   # a capability's JSON output: one spelling for the timestamp, '…Z' or not
        updated = dt.datetime.fromisoformat(updated.replace('Z', '+00:00'))
    case.update(environment_id=data['environment_id'], tags=list(data['tags']), updated_at=updated.isoformat())
    return case
