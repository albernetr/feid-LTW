"""The evidence of one entry of the history, step by step (ltw.evidence/1), the same in every format: what happened in
that run (not the health of the project, which is the status report). Built from the entry's view
(record_view) with its labels already resolved; `lookup` finds the view of an entry a flow or a suite ran."""
from __future__ import annotations

from typing import Callable

FORMAT = 'ltw.evidence/1'

Lookup = Callable[[str], 'dict | None']


def _label(rule: dict, label: str) -> str:
    detail = ' '.join(str(rule[k]) for k in ('path', 'name', 'expected') if rule.get(k) not in (None, ''))
    return f'{label} {detail}'.strip()


def leaf(view: dict, name: str | None = None) -> dict:
    """An API or UI case run: what it sent and received, what it checked, its UI steps."""
    step = {'name': name or view['name'], 'type': view['kind'], 'status': view['status'],
            'duration_ms': view['duration_ms'], 'error': view['error'] or None}
    if view['kind'] == 'api':
        sent = view['request'] or {}
        step['request'] = {'method': sent.get('method'), 'url': sent.get('url'), 'headers': sent.get('headers') or {},
                           'query': sent.get('query') or {}, 'body': sent.get('body'),
                           **({'verify_tls': False} if sent.get('verify_tls') is False else {})}
        step['http_status'] = view['http_status']
        step['response'] = {'body': (view['response'] or {}).get('body', '')}
        step['redirects'] = list((view['response'] or {}).get('redirects') or [])   # followed: each hop is evidence
        step['timeline'] = list((view['response'] or {}).get('timeline') or [])     # where the time went
        step['assertions'] = [{'label': _label(a['rule'], a['label']), 'passed': a['passed'], 'actual': a['actual']}
                              for a in view['assertions']]
    elif view['kind'] == 'ui':
        step['ui_steps'] = [{'label': s['label'], 'passed': s.get('passed', False),
                             'screenshot': _file(view, s.get('screenshot'))} for s in view['steps']]
    step['screenshot'] = _file(view, view['evidence'].get('screenshot'))   # a UI case's last one, or a capture
    return step


def _file(view: dict, name: str | None) -> dict | None:
    """An evidence file of the entry, as the document asks for it to show it: {id, filename}."""
    return {'id': view['id'], 'filename': name} if name else None


def _flow_step(entry: dict, lookup: Lookup) -> dict:
    sub = lookup(entry['run_id']) if entry.get('run_id') else None
    name = entry.get('case_name') or entry.get('alias')
    step = leaf(sub, name=name) if sub else {'name': name or (entry.get('case_id') or '')[:8], 'type': 'api',
                                             'error': entry.get('error')}
    step['status'] = entry.get('status')   # the step's own status rules (a skipped step may have an old run)
    return step


def _suite_step(entry: dict, lookup: Lookup) -> dict:
    sub = lookup(entry['run_id']) if entry.get('run_id') else None
    if sub is None:
        return {'name': entry.get('name') or (entry.get('id') or '')[:8], 'type': entry.get('type'),
                'status': entry.get('status'), 'error': entry.get('error')}
    if entry.get('type') == 'flow':
        return {'name': entry.get('name') or sub['name'], 'type': 'flow', 'status': entry.get('status'),
                'substeps': steps_of(sub, lookup)}
    step = leaf(sub, name=entry.get('name'))
    step['status'] = entry.get('status')
    return step


def steps_of(view: dict, lookup: Lookup) -> list[dict]:
    if view['kind'] == 'suite':
        return [_flow_step(e, lookup) for e in view['children']]
    if view['kind'] == 'suite_group':
        return [_suite_step(e, lookup) for e in view['children']]
    return [leaf(view)]


def build(view: dict, lookup: Lookup, generated_at: str, verdict: dict | None = None) -> dict:
    """`verdict`: {pass, reasoning} the AI gave for this entry, shown first when there is one."""
    steps = steps_of(view, lookup)
    return {'format': FORMAT, 'title': view['name'] or 'Ejecución', 'run_id': view['id'], 'run_type': view['kind'],
            'status': view['status'], 'started_at': view['started_at'], 'finished_at': view['finished_at'],
            'generated_at': generated_at, 'llm_verdict': verdict, 'steps': steps,
            'summary': {'total': len(steps), 'passed': sum(s['status'] == 'passed' for s in steps),
                        'failed': sum(s['status'] in ('failed', 'error') for s in steps),
                        'skipped': sum(s['status'] in ('skipped', 'cancelled') for s in steps)}}


def _entry(view: dict, lookup: Lookup) -> dict:
    if view['kind'] in ('suite', 'suite_group'):
        return {'name': view['name'], 'type': 'flow', 'status': view['status'], 'substeps': steps_of(view, lookup)}
    return leaf(view)


def build_many(title: str, views: list[dict], generated_at: str, verdict: dict | None = None,
               lookup: Lookup = lambda record_id: None, run_type: str = 'conversation') -> dict:
    """Several entries chosen by hand under one title (the turns of a conversation, which never enter the history, or
    some of the history), each one as a step of the report."""
    steps = [_entry(view, lookup) for view in views]
    failed = sum(s['status'] in ('failed', 'error') for s in steps)
    return {'format': FORMAT, 'title': title, 'run_id': None, 'run_type': run_type,
            'status': 'passed' if failed == 0 else 'failed',
            'started_at': views[0]['started_at'] if views else None,
            'finished_at': views[-1]['finished_at'] if views else None,
            'generated_at': generated_at, 'llm_verdict': verdict, 'steps': steps,
            'summary': {'total': len(steps), 'passed': sum(s['status'] == 'passed' for s in steps), 'failed': failed,
                        'skipped': sum(s['status'] in ('skipped', 'cancelled') for s in steps)}}
