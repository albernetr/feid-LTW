"""The orchestrator (E6.3c-2): runs a workflow (its steps in order, sharing variables, retries, failure policy and
cooperative cancel) and a suite (its workflows and loose implementations, in order). Each step goes to the
engine of its kind through `run_step`, which also keeps the execution; the orchestrator only builds the record of
the run and hands it to `record` (decision B: what is saved is decided outside the engines).

The plans are plain data: the definitions live in `materialization` and `test_design`, and whoever calls turns
them into plans. The records keep the shape the history has always read (`case_runs`, `item_runs`)."""
from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable

from .execution_payload import OUTCOMES, when

__all__ = ['WorkflowStepPlan', 'WorkflowPlan', 'SuiteMemberPlan', 'SuitePlan', 'OrchestratorPorts', 'run_workflow',
           'run_suite', 'run_many', 'run_each', 'start_workflow', 'start_suite', 'advance', 'plan_state', 'run_fields',
           'recorded_answer', 'RUNNING']

RUNNING = 'running'   # the status of a summary still in course


@dataclasses.dataclass(frozen=True)
class WorkflowStepPlan:
    alias: str
    implementation_id: str
    environment_id: str | None = None
    enrich: tuple[dict, ...] = ()


@dataclasses.dataclass(frozen=True)
class WorkflowPlan:
    id: str
    name: str
    project_id: str | None
    environment_id: str | None
    steps: tuple[WorkflowStepPlan, ...]
    on_failure: str = 'continue'           # continue | stop
    retries: int = 0
    retry_delay_s: float = 0.0
    variables: dict = dataclasses.field(default_factory=dict)
    draws: tuple[tuple[str, str], ...] = ()   # (alias, dataset id)
    seq_start: int | None = None


@dataclasses.dataclass(frozen=True)
class SuiteMemberPlan:
    kind: str                              # flow | case
    id: str


@dataclasses.dataclass(frozen=True)
class SuitePlan:
    id: str
    name: str
    project_id: str | None
    environment_id: str | None
    members: tuple[SuiteMemberPlan, ...]
    on_failure: str = 'continue'


@dataclasses.dataclass(frozen=True)
class OrchestratorPorts:
    implementation: Callable[[str], dict | None]          # the implementation in the shape its engine reads
    environment: Callable[[str], dict | None]
    workflow: Callable[[str], WorkflowPlan | None]
    run_step: Callable[..., dict]                          # (implementation, environment, variables, context, enrich, meta)
    draw: Callable[[str], dict | None]        # a row of a dataset, at random: {dataset (its name), row (1…), values}
    recorded_context: Callable[[list[dict]], dict]        # last recorded answer of each step (partial retests)
    record: Callable[[dict], dict]
    new_id: Callable[[], str]
    now: Callable[[], str]
    sleep: Callable[[float], None] = time.sleep
    log: Callable[..., None] = lambda event, **fields: None


def _answer_context(result: dict) -> dict | None:
    """What later steps may reference: status, headers and the JSON (or text) body of this step's answer."""
    import json
    response = result.get('response')
    if response is None:
        return None
    try:
        body = json.loads(response.get('body', ''))
    except ValueError:
        body = response.get('body', '')
    return {'http_status': result.get('http_status'), 'headers': response.get('headers', {}), 'body': body}


def recorded_answer(executions, implementation_id: str) -> dict | None:
    """The answer of the latest recorded execution of an implementation that got one: what a step left out of a
    partial retest still gives the steps after it, without calling anything."""
    for found in sorted(executions, key=lambda e: e.started_at, reverse=True):
        if found.implementation_id != implementation_id:
            continue
        exchange = next((s for s in found.steps if 'enriched' in s.attributes and s.response is not None), None)
        if exchange is not None:
            return _answer_context({'response': exchange.response, 'http_status': found.metrics.get('http_status')})
    return None


def _wait(cancel, delay: float, ports: OrchestratorPorts) -> bool:
    """True when the run was cancelled while waiting."""
    if cancel is not None:
        return cancel.wait(delay)
    if delay:
        ports.sleep(delay)
    return False


# --------------------------------------------------------------------------- one step at a time
# A run advances one step per call, so each step can be its own unit of work (an execution recorded as soon as it
# finishes, nothing held while the next one runs). Its state is plain data that travels with the run.

def plan_state(plan) -> dict:
    return {'type': 'workflow' if isinstance(plan, WorkflowPlan) else 'suite', 'plan': dataclasses.asdict(plan)}


def _workflow_plan(data: dict) -> WorkflowPlan:
    return WorkflowPlan(**{**data, 'steps': tuple(WorkflowStepPlan(**{**s, 'enrich': tuple(s['enrich'])})
                                                  for s in data['steps']),
                           'draws': tuple(tuple(d) for d in data['draws'])})


def _suite_plan(data: dict) -> SuitePlan:
    return SuitePlan(**{**data, 'members': tuple(SuiteMemberPlan(**m) for m in data['members'])})


def start_workflow(plan: WorkflowPlan, ports: OrchestratorPorts, *, only_aliases=None, executed_by=None,
                   parent_run_id=None) -> dict:
    """The state of a workflow run that has not run any step yet: its draws taken (the same row for every step) and
    its summary opened. With `only_aliases`, every OTHER step will be skipped (nothing sent, no draw or {{seq}}
    consumed) but its last recorded answer still feeds the context, so a selected step can enrich from it."""
    environment = ports.environment(plan.environment_id) if plan.environment_id else None
    if environment is None:
        raise ValueError('Ambiente inexistente')
    shared = dict(plan.variables or {})
    draws = []
    for alias, dataset_id in plan.draws:
        drawn = ports.draw(dataset_id)
        if drawn is None:
            raise ValueError(f'El conjunto de datos del sorteo «{alias}» ya no existe')
        draws.append({'alias': alias, 'dataset': drawn['dataset'], 'row': drawn['row']})
        for column, value in drawn['values'].items():
            shared.setdefault(f'draw:{alias}.{column}', value)
    summary = {'id': ports.new_id(), 'type': 'suite', 'suite_id': plan.id, 'suite_name': plan.name,
               'project_id': plan.project_id, 'started_at': ports.now(), 'case_runs': [],
               'policy': {'on_failure': plan.on_failure, 'retries': plan.retries}, 'executed_by': executed_by}
    if draws:
        summary['draws'] = draws   # which rows this run used
    if parent_run_id:
        summary['parent_run_id'] = parent_run_id
    return {**plan_state(plan), 'summary': summary, 'shared': shared, 'context': {}, 'seq': plan.seq_start,
            'index': 0, 'halt': None, 'only_aliases': list(only_aliases) if only_aliases is not None else None,
            'progress': [], 'done': False}


def _finish_workflow(state: dict, ports: OrchestratorPorts) -> dict:
    summary = state['summary']
    statuses = [r['status'] for r in summary['case_runs']]
    decisive = [s for s in statuses if s != 'skipped']   # a step left out of a partial retest says nothing
    if 'cancelled' in statuses:
        summary['status'] = 'cancelled'
    elif not decisive:
        summary['status'] = 'skipped'
    else:
        summary['status'] = 'passed' if all(s == 'passed' for s in decisive) else 'failed'
    summary['finished_at'] = ports.now()
    ports.log('suite.finished', suite=summary['suite_name'], status=summary['status'], cases=len(statuses))
    state['done'] = True
    return state


def advance_workflow(state: dict, ports: OrchestratorPorts, *, cancel=None) -> dict:
    """Runs (or skips) the next step and answers the new state; the last one closes the summary (`done`)."""
    plan = _workflow_plan(state['plan'])
    summary, shared, context = state['summary'], state['shared'], state['context']
    if state['index'] >= len(plan.steps):
        state['progress'] = []
        return _finish_workflow(state, ports)
    step = plan.steps[state['index']]
    state['index'] += 1
    implementation_id, alias = step.implementation_id, step.alias
    if state['halt'] is None and cancel is not None and cancel.is_set():
        state['halt'] = 'cancelled'
    entry = None
    if state['halt']:
        summary['case_runs'].append({'case_id': implementation_id,
                                     'status': 'cancelled' if state['halt'] == 'cancelled' else 'skipped'})
    elif state['only_aliases'] is not None and alias not in state['only_aliases']:
        captured = ports.recorded_context([{'case_id': implementation_id, 'alias': alias}]).get(alias)
        if captured is not None:
            context[alias] = captured
        entry = {'case_id': implementation_id, 'alias': alias, 'status': 'skipped'}
        summary['case_runs'].append(entry)
    else:
        environment = ports.environment(plan.environment_id)
        implementation = ports.implementation(implementation_id)
        step_env = ports.environment(step.environment_id) if step.environment_id else environment
        if implementation is None or step_env is None:
            reason = 'Caso inexistente' if implementation is None else 'Ambiente del paso inexistente'
            entry = {'case_id': implementation_id, 'alias': alias, 'status': 'error', 'error': reason}
            summary['case_runs'].append(entry)
            if plan.on_failure == 'stop':
                state['halt'] = 'stopped'
        else:
            if state['seq'] is not None:
                shared['seq'] = str(state['seq'])   # the same value for every retry of this step
                state['seq'] += 1
            attempts = 0
            while True:
                attempts += 1
                result = ports.run_step(implementation, step_env, shared, context, list(step.enrich),
                                        {'suite_id': plan.id, 'suite_name': plan.name, 'alias': alias,
                                         'step_index': len(summary['case_runs']) + 1,
                                         'executed_by': summary.get('executed_by'), 'suite_run_id': summary['id']})
                if result['status'] == 'passed' or attempts > int(implementation.get('retries', plan.retries)):
                    break
                if _wait(cancel, plan.retry_delay_s, ports):
                    break
            if result['status'] == 'passed':
                shared.update(result.get('extracted') or {})
            captured = _answer_context(result)
            if captured is not None:
                context[alias] = captured
            entry = {'case_id': implementation_id, 'alias': alias, 'case_name': implementation.get('name', ''),
                     'run_id': result['id'], 'status': result['status'], 'attempts': attempts,
                     'environment': step_env.get('name', '')}
            if result.get('error'):
                entry['error'] = result['error']
            summary['case_runs'].append(entry)
            if result['status'] != 'passed' and plan.on_failure == 'stop':
                state['halt'] = 'stopped'
    state['progress'] = [entry] if entry else []
    if state['index'] >= len(plan.steps):
        _finish_workflow(state, ports)
    return state


def start_suite(plan: SuitePlan, ports: OrchestratorPorts, *, executed_by=None) -> dict:
    summary = {'id': ports.new_id(), 'type': 'suite_group', 'group_id': plan.id, 'group_name': plan.name,
               'project_id': plan.project_id, 'started_at': ports.now(), 'item_runs': [], 'executed_by': executed_by}
    return {**plan_state(plan), 'summary': summary, 'index': 0, 'halt': None, 'current': None, 'progress': [], 'done': False}


def _close_member(state: dict, plan: SuitePlan, entry: dict) -> None:
    state['summary']['item_runs'].append(entry)
    state['progress'].append(entry)
    if entry['status'] != 'passed' and plan.on_failure == 'stop':
        state['halt'] = 'stopped'


def advance_suite(state: dict, ports: OrchestratorPorts, *, cancel=None) -> dict:
    """Advances the suite one step: one step of the workflow in course, or its next member. A workflow member keeps
    its own run inside the suite's (`record` keeps it when it finishes)."""
    plan = _suite_plan(state['plan'])
    summary = state['summary']
    state['progress'] = []
    if state['current'] is not None:   # a workflow member in course
        current = advance_workflow(state['current'], ports, cancel=cancel)
        state['current'] = current
        state['progress'].extend(current['progress'])
        if current['done']:
            result = ports.record(current['summary'])
            member = plan.members[state['index'] - 1]
            _close_member(state, plan, {'type': 'flow', 'id': member.id, 'name': current['plan']['name'],
                                        'run_id': result['id'], 'status': result['status']})
            state['current'] = None
    elif state['index'] < len(plan.members):
        member = plan.members[state['index']]
        state['index'] += 1
        if state['halt'] is None and cancel is not None and cancel.is_set():
            state['halt'] = 'cancelled'
        if state['halt']:
            _close_member(state, plan, {'type': member.kind, 'id': member.id,
                                        'status': 'cancelled' if state['halt'] == 'cancelled' else 'skipped'})
        elif member.kind == 'flow':
            flow = ports.workflow(member.id)
            if flow is None:
                _close_member(state, plan, {'type': 'flow', 'id': member.id, 'status': 'error',
                                            'error': 'Flujo inexistente'})
            else:
                try:
                    state['current'] = start_workflow(flow, ports, executed_by=summary.get('executed_by'),
                                                      parent_run_id=summary['id'])
                    ports.record({**state['current']['summary'], 'status': RUNNING})   # in course: its steps point to it
                except ValueError as exc:
                    _close_member(state, plan, {'type': 'flow', 'id': member.id, 'name': flow.name,
                                                'status': 'error', 'error': str(exc)})
        else:
            environment = ports.environment(plan.environment_id) if plan.environment_id else None
            implementation = ports.implementation(member.id)
            if implementation is None or environment is None:
                reason = 'Caso inexistente' if implementation is None else 'Esta suite no tiene ambiente para casos sueltos'
                _close_member(state, plan, {'type': 'case', 'id': member.id, 'status': 'error', 'error': reason})
            else:
                result = ports.run_step(implementation, environment, {}, None, None,
                                        {'suite_group_id': plan.id, 'executed_by': summary.get('executed_by'),
                                         'suite_group_run_id': summary['id']})
                _close_member(state, plan, {'type': 'case', 'id': member.id, 'name': implementation.get('name', ''),
                                            'run_id': result['id'], 'status': result['status']})
    if state['current'] is None and state['index'] >= len(plan.members):
        statuses = [r['status'] for r in summary['item_runs']]
        if 'cancelled' in statuses:
            summary['status'] = 'cancelled'
        else:
            summary['status'] = 'passed' if statuses and all(s == 'passed' for s in statuses) else 'failed'
        summary['finished_at'] = ports.now()
        ports.log('suite_group.finished', group=summary['group_name'], status=summary['status'], items=len(statuses))
        state['done'] = True
    return state


def advance(state: dict, ports: OrchestratorPorts, *, cancel=None) -> dict:
    return (advance_workflow if state['type'] == 'workflow' else advance_suite)(state, ports, cancel=cancel)


def run_workflow(plan: WorkflowPlan, ports: OrchestratorPorts, *, cancel=None, on_progress=None, only_aliases=None,
                 executed_by=None, parent_run_id=None) -> dict:
    """The whole workflow in one call (start, then advance until done)."""
    state = start_workflow(plan, ports, only_aliases=only_aliases, executed_by=executed_by, parent_run_id=parent_run_id)
    while not state['done']:
        state = advance_workflow(state, ports, cancel=cancel)
        for entry in state['progress'] if on_progress else ():
            on_progress(entry)
    return ports.record(state['summary'])


def run_suite(plan: SuitePlan, ports: OrchestratorPorts, *, cancel=None, on_progress=None, executed_by=None) -> dict:
    """The whole suite in one call. Workflows run whole (draws, variables, chaining); a loose implementation runs
    once against the suite's environment."""
    state = start_suite(plan, ports, executed_by=executed_by)
    ports.record({**state['summary'], 'status': RUNNING})   # in course: its workflows' runs point to it
    while not state['done']:
        state = advance_suite(state, ports, cancel=cancel)
        for entry in state['progress'] if on_progress else ():
            on_progress(entry)
    return ports.record(state['summary'])


_SUMMARY_KEYS = {'id', 'project_id', 'started_at', 'finished_at', 'status', 'executed_by', 'case_runs', 'item_runs',
                 'suite_id', 'group_id', 'parent_run_id'}


def run_fields(summary: dict) -> dict:
    """A run summary (of a workflow or a suite, finished or in course) as the fields of its TestRun, but for the
    project and the trigger, which belong to whoever started it. What the summary says besides (its type, name,
    policy) stays in the run's attributes."""
    status = summary.get('status')
    finished = status not in (None, RUNNING)
    started = when(summary.get('started_at'))
    ended = when(summary.get('finished_at')) if finished else None
    return {'id': summary['id'], 'target_type': 'WORKFLOW' if summary.get('type') == 'suite' else 'SUITE',
            'target_id': summary.get('suite_id') or summary.get('group_id'),
            'parent_run_id': summary.get('parent_run_id'), 'requested_by': summary.get('executed_by'),
            'execution_status': 'FINISHED' if finished else 'RUNNING', 'outcome': OUTCOMES.get(status) if finished else None,
            'started_at': started, 'finished_at': ended,
            'duration_ms': round((ended - started).total_seconds() * 1000, 2) if ended else None,
            'correlation_id': summary.get('parent_run_id') or summary['id'],
            'summary': {k: summary[k] for k in ('case_runs', 'item_runs') if k in summary},
            'attributes': {k: v for k, v in summary.items() if k not in _SUMMARY_KEYS}}


def run_many(run_one: Callable[[], dict], count: int, *, cancel=None, on_run=None) -> dict:
    """The same workflow `count` times in a row; each run draws its data again."""
    if count < 1:
        raise ValueError('La cantidad debe ser al menos 1')
    runs = []
    for index in range(1, count + 1):
        if cancel is not None and cancel.is_set():
            break
        result = run_one()
        runs.append(result)
        if on_run:
            on_run(index, result)
    passed = sum(1 for r in runs if r['status'] == 'passed')
    return {'total': count, 'completed': len(runs), 'passed': passed, 'failed': len(runs) - passed, 'runs': runs}


def run_each(ids: list[str], run_one: Callable[[str], dict | None], *, cancel=None, on_run=None) -> dict:
    """Each of `ids` once, in order (a missing one is skipped): «run all» and «run selected» alike."""
    runs = []
    for index, identifier in enumerate(ids, 1):
        if cancel is not None and cancel.is_set():
            break
        result = run_one(identifier)
        if result is None:
            continue
        runs.append(result)
        if on_run:
            on_run(index, result)
    passed = sum(1 for r in runs if r['status'] == 'passed')
    return {'total': len(ids), 'completed': len(runs), 'passed': passed, 'failed': len(runs) - passed, 'runs': runs}
