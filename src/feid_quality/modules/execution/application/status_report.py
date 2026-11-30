"""The executive status report (`ltw.status/1`, moved from the v1 `reporting.collect`, CR-2): what is healthy, what
changed, what is failing and since when, over the project's execution history. Pure: the caller hands in the
executions and runs, the tests, flows and suites it describes (by plain rows, since they live in other modules), the
schedules, and what still lives outside (the observer and whether the scheduler runs). Same rules as the v1."""
from __future__ import annotations

import datetime as dt
import statistics

from ..domain.execution import ExecutionStatus, TestExecution, TestRun
from ..domain.schedule import Schedule

FORMAT = 'ltw.status/1'
RANGES = (7, 14, 30, 90)
GREEN_RATE, AMBER_RATE = 0.95, 0.80
DECISIVE = ('passed', 'failed', 'error')            # cancelled / skipped say nothing about health
RAG = {'green': 'VERDE', 'amber': 'ÁMBAR', 'red': 'ROJO', 'grey': 'SIN DATOS'}
RAG_COLOR = {'green': '#16a34a', 'amber': '#d97706', 'red': '#dc2626', 'grey': '#6b7280'}
_STATUS = {'PASSED': 'passed', 'FAILED': 'failed', 'ERROR': 'error', 'CANCELLED': 'cancelled', 'SKIPPED': 'skipped'}


def _aware(value: dt.datetime | None) -> dt.datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)


def _iso(value: dt.datetime | None) -> str | None:
    return None if value is None else _aware(value).isoformat()


def _pct(value):
    return None if value is None else round(value * 100, 1)


def _rate(passed, total):
    return None if not total else passed / total


def _local_day(moment: dt.datetime) -> dt.date:
    return moment.astimezone().date()


def _status(item: TestExecution | TestRun) -> str:
    if item.execution_status is not ExecutionStatus.FINISHED or item.outcome is None:
        return 'running'
    return _STATUS[item.outcome.value]


def maturity(executions: list[TestExecution], implementation_ids) -> dict:
    """How mature a set of tests is (a component's), from how they really behave — the same traffic light as the
    report, not a label someone sets: the latest decisive execution of each test says whether it passes today, and
    the colour comes from the share of tests WITH data that pass. {rag, passed, with_data, total}."""
    wanted = set(implementation_ids)
    if not wanted:
        return {'rag': 'grey', 'passed': 0, 'with_data': 0, 'total': 0}
    latest = {}
    for found in sorted((e for e in executions if e.implementation_id in wanted and _status(e) in DECISIVE),
                        key=lambda e: _aware(e.started_at) or dt.datetime.min.replace(tzinfo=dt.timezone.utc)):
        latest[found.implementation_id] = _status(found)
    passed, with_data = sum(1 for status in latest.values() if status == 'passed'), len(latest)
    rate = _rate(passed, with_data)
    rag = 'grey' if rate is None else ('green' if rate >= GREEN_RATE else ('amber' if rate >= AMBER_RATE else 'red'))
    return {'rag': rag, 'passed': passed, 'with_data': with_data, 'total': len(wanted)}


def _response_ms(execution: TestExecution):
    """The response time the test measured (its metric), not how long the whole execution took."""
    return {**(execution.attributes or {}), **(execution.metrics or {})}.get('duration_ms')


def _failure_text(execution: TestExecution) -> str:
    import json
    for evaluation in execution.evaluations:
        if not evaluation.passed:
            rule = evaluation.rule or {}
            return (f'{rule.get("type", "aserción")} {rule.get("path", "")} → obtenido '
                    f'{json.dumps(evaluation.actual, ensure_ascii=False, default=str)[:120]}').replace('  ', ' ')
    return (execution.error_message or '')[:200]


def _trend(decisive: list[dict], now: dt.datetime, days: int) -> list[dict]:
    rows = []
    for offset in range(days - 1, -1, -1):
        day = _local_day(now) - dt.timedelta(days=offset)
        todays = [r for r in decisive if _local_day(r['t']) == day]
        ok = sum(r['status'] == 'passed' for r in todays)
        rows.append({'day': day.isoformat(), 'runs': len(todays), 'passed': ok, 'failed': len(todays) - ok,
                     'success_rate': _pct(_rate(ok, len(todays)))})
    return rows


def results(decisive: list[dict], now: dt.datetime, days: int) -> dict:
    """How one thing has done: its last result, and its rate in the period against the one before. `decisive`: its
    entries with a decisive result, oldest first."""
    start, previous_start = now - dt.timedelta(days=days), now - dt.timedelta(days=2 * days)
    period = [r for r in decisive if start <= r['t'] <= now]
    previous = [r for r in decisive if previous_start <= r['t'] < start]
    rate = _rate(sum(r['status'] == 'passed' for r in period), len(period))
    before = _rate(sum(r['status'] == 'passed' for r in previous), len(previous))
    last = decisive[-1] if decisive else None
    return {'status': last['status'] if last else 'never', 'last_run': _iso(last['t']) if last else None,
            'runs': len(period), 'success_rate': _pct(rate), 'success_rate_previous': _pct(before),
            'delta': None if rate is None or before is None else round((rate - before) * 100, 1)}


def _grouped_rows(targets: list[dict], runs: list[dict], now: dt.datetime, days: int, extra) -> list[dict]:
    rows = []
    for target in targets:
        mine = [r for r in runs if r['target_id'] == target['id'] and r['status'] in DECISIVE]
        last, found = (mine[-1] if mine else None), results(mine, now, days)
        row = {'name': target['name'], **{k: found[k] for k in ('status', 'last_run', 'runs', 'success_rate', 'delta')},
               'spark': [r['status'] for r in mine[-12:]], 'run_id': last['id'] if last else None}
        row.update(extra(target, last))
        rows.append(row)
    rows.sort(key=lambda s: ({'failed': 0, 'error': 0, 'never': 1, 'passed': 2}.get(s['status'], 2), s['name'].lower()))
    return rows


def build(*, project: dict, cases: list[dict], executions: list[TestExecution], runs: list[TestRun],
          workflows: list[dict], suites: list[dict], schedules: list[Schedule], observer: list[dict],
          scheduler_running: bool, days: int = 14, now: dt.datetime | None = None, notes: str = '',
          title: str = '') -> dict:
    """`cases`: {id, name, target, owner}; `workflows`: {id, name, steps}; `suites`: {id, name, members};
    `observer`: one row per observed module, {module, drift, unbaselined, company, owner}."""
    now = now or dt.datetime.now(dt.timezone.utc)
    start, previous_start = now - dt.timedelta(days=days), now - dt.timedelta(days=2 * days)
    in_period = lambda r: start <= r['t'] <= now                                        # noqa: E731
    in_previous = lambda r: previous_start <= r['t'] < start                            # noqa: E731
    by_case = {c['id']: c for c in cases}

    case_runs = sorted(({'id': e.id, 'case_id': e.implementation_id, 't': _aware(e.started_at), 'status': _status(e),
                         'duration_ms': _response_ms(e), 'execution': e} for e in executions
                        if e.implementation_id is not None), key=lambda r: r['t'])
    flow_runs = sorted(({'id': r.id, 'target_id': r.target_id, 't': _aware(r.started_at), 'status': _status(r),
                         'finished': _aware(r.finished_at)} for r in runs
                        if r.target_type.value == 'WORKFLOW' and r.execution_status is ExecutionStatus.FINISHED),
                       key=lambda r: r['t'])
    suite_runs = sorted(({'id': r.id, 'target_id': r.target_id, 't': _aware(r.started_at), 'status': _status(r)}
                         for r in runs if r.target_type.value == 'SUITE'
                         and r.execution_status is ExecutionStatus.FINISHED), key=lambda r: r['t'])

    decisive = [r for r in case_runs if in_period(r) and r['status'] in DECISIVE]
    decisive_prev = [r for r in case_runs if in_previous(r) and r['status'] in DECISIVE]
    rate = _rate(sum(r['status'] == 'passed' for r in decisive), len(decisive))
    rate_prev = _rate(sum(r['status'] == 'passed' for r in decisive_prev), len(decisive_prev))

    # current health: the latest decisive execution of every case
    latest, history = {}, {}
    for run in case_runs:
        if run['case_id'] in by_case and run['status'] in DECISIVE:
            latest[run['case_id']] = run
            history.setdefault(run['case_id'], []).append(run)
    counts = {'total': len(cases), 'passed': 0, 'failed': 0, 'error': 0, 'never': 0}
    failing = []
    for case_id, case in by_case.items():
        last = latest.get(case_id)
        if last is None:
            counts['never'] += 1
        elif last['status'] == 'passed':
            counts['passed'] += 1
        else:
            counts[last['status']] += 1
            streak, since = 0, last
            for run in reversed(history[case_id]):
                if run['status'] == 'passed':
                    break
                streak += 1
                since = run
            failing.append({'case_id': case_id, 'name': case['name'], 'target': case['target'], 'status': last['status'],
                            'since': _iso(since['t']), 'last_run': _iso(last['t']), 'consecutive_failures': streak,
                            'detail': _failure_text(last['execution']), 'run_id': last['id'], 'owner_hint': case['owner']})
    failing.sort(key=lambda f: (-f['consecutive_failures'], f['name'].lower()))

    def flow_extra(target, last):
        duration = None
        if last and last['finished']:
            duration = round((last['finished'] - last['t']).total_seconds() * 1000)
        return {'suite_id': target['id'], 'steps': target['steps'], 'last_duration_ms': duration}
    flow_rows = _grouped_rows(workflows, flow_runs, now, days, flow_extra)
    suite_rows = _grouped_rows(suites, suite_runs, now, days,
                               lambda target, last: {'group_id': target['id'], 'members': target['members']})

    unstable = []
    for case_id, items in history.items():
        window = [r['status'] == 'passed' for r in items if in_period(r)]
        flips = sum(1 for a, b in zip(window, window[1:]) if a != b)
        if flips >= 2:       # one pass→fail is a regression (see «failing»); back and forth is instability
            unstable.append({'case_id': case_id, 'name': by_case[case_id]['name'], 'runs': len(window), 'flips': flips,
                             'pass_rate': _pct(_rate(sum(window), len(window)))})
    unstable.sort(key=lambda u: (-u['flips'], u['name'].lower()))

    durations = {}
    for run in case_runs:
        if in_period(run) and run['duration_ms'] and run['case_id'] in by_case:
            durations.setdefault(run['case_id'], []).append(run['duration_ms'])
    slow = sorted(({'case_id': cid, 'name': by_case[cid]['name'], 'runs': len(v), 'avg_ms': round(statistics.mean(v)),
                    'max_ms': round(max(v))} for cid, v in durations.items()), key=lambda s: -s['avg_ms'])[:5]
    all_durations = [d for v in durations.values() for d in v]

    drift = [m for m in observer if m['drift']]
    enabled = [s for s in schedules if s.enabled]
    overdue = [s for s in enabled if s.next_run_at and _aware(s.next_run_at) < now - dt.timedelta(minutes=10)]

    kpis = {'success_rate': _pct(rate), 'success_rate_previous': _pct(rate_prev),
            'delta': None if rate is None or rate_prev is None else round((rate - rate_prev) * 100, 1),
            'executions': len(decisive), 'executions_previous': len(decisive_prev), 'cases': counts,
            'suites_total': len(flow_rows), 'suites_healthy': sum(s['status'] == 'passed' for s in flow_rows),
            'suites_failing': sum(s['status'] in ('failed', 'error') for s in flow_rows),
            'suites_never_run': sum(s['status'] == 'never' for s in flow_rows),
            'suite_groups_total': len(suite_rows), 'suite_groups_healthy': sum(s['status'] == 'passed' for s in suite_rows),
            'suite_groups_failing': sum(s['status'] in ('failed', 'error') for s in suite_rows),
            'suite_groups_never_run': sum(s['status'] == 'never' for s in suite_rows),
            'avg_response_ms': round(statistics.mean(all_durations)) if all_durations else None}
    level, reasons = _traffic_light(kpis, drift, overdue, scheduler_running)
    report = {'format': FORMAT, 'title': title or 'Reporte de estatus de pruebas', 'generated_at': now.isoformat(),
              'notes': notes, 'tool': {'name': 'local-test-workspace'}, 'project': project,
              'period': {'days': days, 'from': start.isoformat(), 'to': now.isoformat()},
              'rag': {'level': level, 'label': RAG[level], 'reasons': reasons},
              'kpis': kpis, 'trend': _trend(decisive, now, days), 'suites': flow_rows, 'suite_groups': suite_rows,
              'failing': failing, 'unstable': unstable[:8], 'slow': slow,
              'observer': {'modules': len(observer), 'with_changes': len(drift),
                           'unbaselined': sum(m['unbaselined'] for m in observer),
                           'changes': [{'module': m['module'], 'pending': m['drift'], 'company': m.get('company', ''),
                                        'owner': m.get('owner', '')} for m in drift]},
              'schedules': {'total': len(schedules), 'enabled': len(enabled), 'overdue': len(overdue),
                            'scheduler_running': scheduler_running},
              'thresholds': {'green_at_least': GREEN_RATE * 100, 'red_below': AMBER_RATE * 100}}
    report['headline'] = headline(report)
    return report


def _traffic_light(kpis, drift, overdue, scheduler_on):
    reasons = []
    cases = kpis['cases']
    if kpis['executions'] == 0 and cases['passed'] + cases['failed'] + cases['error'] == 0:
        return 'grey', ['Todavía no hay ejecuciones en el periodo: no se puede opinar sobre la salud.']
    level = 'green'

    def worsen(to, reason):
        nonlocal level
        order = ['green', 'amber', 'red']
        level = order[max(order.index(level), order.index(to))]
        reasons.append(reason)
    rate = kpis['success_rate']
    if kpis['suites_failing']:
        worsen('red', f'{kpis["suites_failing"]} flujo(s) fallan en su última ejecución.')
    if kpis['suite_groups_failing']:
        worsen('red', f'{kpis["suite_groups_failing"]} suite(s) fallan en su última ejecución.')
    if rate is not None and rate < AMBER_RATE * 100:
        worsen('red', f'La tasa de éxito del periodo es {rate}% (mínimo aceptable {int(AMBER_RATE * 100)}%).')
    elif rate is not None and rate < GREEN_RATE * 100:
        worsen('amber', f'La tasa de éxito del periodo es {rate}% (objetivo {int(GREEN_RATE * 100)}%).')
    failing = cases['failed'] + cases['error']
    if failing:
        worsen('amber', f'{failing} caso(s) fallan en su última ejecución.')
    if drift:
        worsen('amber', f'{sum(m["drift"] for m in drift)} cambio(s) sin aviso detectados en {len(drift)} componente(s) observados.')
    if overdue:
        worsen('amber', f'{len(overdue)} programación(es) vencidas sin ejecutarse' + ('' if scheduler_on else ' (el scheduler está detenido).'))
    if kpis['suites_never_run']:
        reasons.append(f'{kpis["suites_never_run"]} flujo(s) nunca se han ejecutado (informativo).')
    if kpis['suite_groups_never_run']:
        reasons.append(f'{kpis["suite_groups_never_run"]} suite(s) nunca se han ejecutado (informativo).')
    if level == 'green' and not reasons:
        reasons.append('Todo lo ejecutado pasa y no hay cambios pendientes.')
    return level, reasons


def headline(report: dict) -> str:
    k, rag = report['kpis'], report['rag']['level']
    days = report['period']['days']
    if rag == 'grey':
        return 'Aún no hay ejecuciones para valorar el estado.'
    trend = ''
    if k['delta'] is not None:
        trend = f' ({"+" if k["delta"] >= 0 else ""}{k["delta"]} puntos frente a los {days} días anteriores)'
    text = f'{k["suites_healthy"]} de {k["suites_total"]} flujos sanos' if k['suites_total'] else 'Sin flujos definidos'
    if k['suite_groups_total']:
        text += f'; {k["suite_groups_healthy"]} de {k["suite_groups_total"]} suites sanas'
    failing = k['cases']['failed'] + k['cases']['error']
    return f'{text}; tasa de éxito {k["success_rate"]}%{trend}; {failing} caso(s) fallando de {k["cases"]["total"]}.'


def when(iso: str | None) -> str:
    """A report timestamp as local time, for people."""
    if not iso:
        return '—'
    try:
        moment = dt.datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return _aware(moment).astimezone().strftime('%Y-%m-%d %H:%M')


def arrow(delta) -> str:
    return '—' if delta is None else (f'▲ +{delta}' if delta > 0 else (f'▼ {delta}' if delta < 0 else '= 0'))


def summary_text(report: dict) -> str:
    """Short plain text for an email or chat message."""
    lines = [f'{report["title"]} — {report["project"]["name"]} (últimos {report["period"]["days"]} días)',
             f'Estado {report["rag"]["label"]}: {report["headline"]}']
    lines += [f'- {r}' for r in report['rag']['reasons']]
    for f in report['failing'][:5]:
        lines.append(f'• Falla: {f["name"]} desde {when(f["since"])} ({f["consecutive_failures"]} ejecución(es) '
                     f'seguidas) — {f["detail"][:100]}')
    return '\n'.join(lines)
