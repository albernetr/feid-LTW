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
from typing import Any

__all__ = ['WorkflowStepPlan', 'WorkflowPlan', 'SuiteMemberPlan', 'SuitePlan', 'OrchestratorPorts', 'run_workflow',
           'run_suite', 'run_many', 'run_each']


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
    draws: tuple[tuple[str, str], ...] = ()   # (alias, dataset name)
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
    draw: Callable[[str, str | None], dict | None]        # one row of a dataset, chosen at random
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


def _wait(cancel, delay: float, ports: OrchestratorPorts) -> bool:
    """True when the run was cancelled while waiting."""
    if cancel is not None:
        return cancel.wait(delay)
    if delay:
        ports.sleep(delay)
    return False


def run_workflow(plan: WorkflowPlan, ports: OrchestratorPorts, *, cancel=None, on_progress=None, only_aliases=None,
                 executed_by=None, parent_run_id=None) -> dict:
    """With `only_aliases`, every OTHER step is skipped (nothing sent, no draw or {{seq}} consumed) but its last
    recorded answer still feeds the context, so a selected step can enrich from it (a partial retest)."""
    environment = ports.environment(plan.environment_id) if plan.environment_id else None
    if environment is None:
        raise ValueError('Ambiente inexistente')
    shared = dict(plan.variables or {})
    for alias, dataset in plan.draws:   # once per run: the same row for every step
        row = ports.draw(dataset, plan.project_id)
        for column, value in (row or {}).items():
            shared.setdefault(f'draw:{alias}.{column}', value)
    seq = plan.seq_start
    summary = {'id': ports.new_id(), 'type': 'suite', 'suite_id': plan.id, 'suite_name': plan.name,
               'project_id': plan.project_id, 'started_at': ports.now(), 'case_runs': [],
               'policy': {'on_failure': plan.on_failure, 'retries': plan.retries}, 'executed_by': executed_by}
    if parent_run_id:
        summary['parent_run_id'] = parent_run_id
    halt = None   # None | 'stopped' | 'cancelled'
    context: dict[str, Any] = {}
    for step in plan.steps:
        implementation_id, alias = step.implementation_id, step.alias
        if halt is None and cancel is not None and cancel.is_set():
            halt = 'cancelled'
        if halt:
            summary['case_runs'].append({'case_id': implementation_id,
                                         'status': 'cancelled' if halt == 'cancelled' else 'skipped'})
            continue
        if only_aliases is not None and alias not in only_aliases:
            captured = ports.recorded_context([{'case_id': implementation_id, 'alias': alias}]).get(alias)
            if captured is not None:
                context[alias] = captured
            summary['case_runs'].append({'case_id': implementation_id, 'alias': alias, 'status': 'skipped'})
            if on_progress:
                on_progress(summary['case_runs'][-1])
            continue
        implementation = ports.implementation(implementation_id)
        step_env = ports.environment(step.environment_id) if step.environment_id else environment
        if implementation is None or step_env is None:
            reason = 'Caso inexistente' if implementation is None else 'Ambiente del paso inexistente'
            summary['case_runs'].append({'case_id': implementation_id, 'alias': alias, 'status': 'error', 'error': reason})
            if plan.on_failure == 'stop':
                halt = 'stopped'
            continue
        if seq is not None:
            shared['seq'] = str(seq)   # the same value for every retry of this step; the next one gets seq + 1
            seq += 1
        attempts = 0
        while True:
            attempts += 1
            result = ports.run_step(implementation, step_env, shared, context, list(step.enrich),
                                    {'suite_id': plan.id, 'suite_name': plan.name, 'alias': alias,
                                     'step_index': len(summary['case_runs']) + 1, 'executed_by': executed_by,
                                     'suite_run_id': summary['id']})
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
        if on_progress:
            on_progress(entry)
        if result['status'] != 'passed' and plan.on_failure == 'stop':
            halt = 'stopped'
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
    return ports.record(summary)


def run_suite(plan: SuitePlan, ports: OrchestratorPorts, *, cancel=None, on_progress=None, executed_by=None) -> dict:
    """Workflows run whole (draws, variables, chaining); a loose implementation runs once against the suite's
    environment. One combined record, with the runs of its workflows inside it."""
    environment = ports.environment(plan.environment_id) if plan.environment_id else None
    summary = {'id': ports.new_id(), 'type': 'suite_group', 'group_id': plan.id, 'group_name': plan.name,
               'project_id': plan.project_id, 'started_at': ports.now(), 'item_runs': [], 'executed_by': executed_by}
    halt = None
    for member in plan.members:
        if halt is None and cancel is not None and cancel.is_set():
            halt = 'cancelled'
        if halt:
            summary['item_runs'].append({'type': member.kind, 'id': member.id,
                                         'status': 'cancelled' if halt == 'cancelled' else 'skipped'})
            continue
        if member.kind == 'flow':
            flow = ports.workflow(member.id)
            if flow is None:
                entry = {'type': 'flow', 'id': member.id, 'status': 'error', 'error': 'Flujo inexistente'}
            else:
                result = run_workflow(flow, ports, cancel=cancel, on_progress=on_progress, executed_by=executed_by,
                                      parent_run_id=summary['id'])
                entry = {'type': 'flow', 'id': member.id, 'name': flow.name, 'run_id': result['id'],
                         'status': result['status']}
        else:
            implementation = ports.implementation(member.id)
            if implementation is None or environment is None:
                reason = 'Caso inexistente' if implementation is None else 'Esta suite no tiene ambiente para casos sueltos'
                entry = {'type': 'case', 'id': member.id, 'status': 'error', 'error': reason}
            else:
                result = ports.run_step(implementation, environment, {}, None, None,
                                        {'suite_group_id': plan.id, 'executed_by': executed_by,
                                         'suite_group_run_id': summary['id']})
                entry = {'type': 'case', 'id': member.id, 'name': implementation.get('name', ''),
                         'run_id': result['id'], 'status': result['status']}
        summary['item_runs'].append(entry)
        if on_progress:
            on_progress(entry)
        if entry['status'] != 'passed' and plan.on_failure == 'stop':
            halt = 'stopped'
    statuses = [r['status'] for r in summary['item_runs']]
    if 'cancelled' in statuses:
        summary['status'] = 'cancelled'
    else:
        summary['status'] = 'passed' if statuses and all(s == 'passed' for s in statuses) else 'failed'
    summary['finished_at'] = ports.now()
    ports.log('suite_group.finished', group=summary['group_name'], status=summary['status'], items=len(statuses))
    return ports.record(summary)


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
