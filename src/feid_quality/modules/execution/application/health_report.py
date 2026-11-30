"""How one test or one suite has done over time (moved from the v1 `reporting.py`, CR-14): its last result, its rate
against the previous period, its executions by day and, of a suite, how each member did the last time IT ran (not the
member's own history). Pure: the caller hands in the history and the names."""
from __future__ import annotations

import datetime as dt
import statistics

from ..domain.execution import ExecutionStatus, TestExecution, TestRun
from .status_report import DECISIVE, _aware, _failure_text, _iso, _response_ms, _status, _trend, results

RECENT = 20


def _report(target: dict, decisive: list[dict], days: int, now: dt.datetime, **more) -> dict:
    return {'title': target['name'], 'target_id': target['id'], 'generated_at': now.isoformat(), 'period': {'days': days},
            **results(decisive, now, days), 'trend': _trend(decisive, now, days), **more}


def of_suite(target: dict, members: list[dict], runs: list[TestRun], *, days: int = 14, now: dt.datetime) -> dict:
    """`target`: {id, name}; `members`: {type: flow | case, id, name}, in order."""
    mine = sorted((r for r in runs if r.target_type.value == 'SUITE' and r.target_id == target['id']
                   and r.execution_status is ExecutionStatus.FINISHED), key=lambda r: _aware(r.started_at))
    decisive = [{'t': _aware(r.started_at), 'status': _status(r), 'run': r} for r in mine if _status(r) in DECISIVE]
    last = (decisive[-1]['run'].summary.get('item_runs') if decisive else None) or []
    ran = {(i.get('type'), i.get('id')): i for i in last}
    rows = []
    for member in members:
        entry = ran.get((member['type'], member['id']))
        rows.append({**member, 'name': (entry or {}).get('name') or member['name'],
                     'status': entry['status'] if entry else 'never'})
    return _report(target, decisive, days, now, kind='suite', members=rows)


def of_case(target: dict, executions: list[TestExecution], *, days: int = 14, now: dt.datetime) -> dict:
    """`target`: {id, name, request (method and path, of an API test)}."""
    decisive = sorted(({'t': _aware(e.started_at), 'status': _status(e), 'duration_ms': _response_ms(e), 'execution': e}
                       for e in executions if e.implementation_id == target['id'] and _status(e) in DECISIVE),
                      key=lambda r: r['t'])
    start = now - dt.timedelta(days=days)
    durations = [r['duration_ms'] for r in decisive if start <= r['t'] <= now and r['duration_ms']]
    recent = [{'started_at': _iso(r['t']), 'status': r['status'], 'duration_ms': r['duration_ms'],
               'detail': _failure_text(r['execution']) if r['status'] != 'passed' else ''}
              for r in reversed(decisive[-RECENT:])]
    return _report(target, decisive, days, now, kind='case', request=target.get('request') or '', recent=recent,
                   avg_duration_ms=round(statistics.mean(durations)) if durations else None)
