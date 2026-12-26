"""What one entry of the history is, ready to be read (CR-1, CR-21): an execution (an API or UI case, a capture) or
the run of a flow or a suite, with what it sent and received, what it checked, its steps, its evidence files and,
for a flow or a suite, the entries it ran. Built from the stored execution or run, never from a screen's state."""
from __future__ import annotations

from ..domain.execution import TestExecution, TestRun

KINDS_OF_RUN = {'WORKFLOW': 'suite', 'SUITE': 'suite_group'}   # as the reports name them
EVIDENCE_KEYS = {'SCREENSHOT': 'screenshot', 'TRACE': 'trace', 'VIDEO': 'video'}


def status_of(outcome) -> str | None:
    return outcome.value.lower() if outcome is not None else None


def of_execution(e: TestExecution) -> dict:
    attributes = dict(e.attributes)
    exchange = next((s for s in e.steps if 'enriched' in s.attributes), None)   # the HTTP exchange of an API case
    browser = [dict(s.attributes) for s in e.steps if 'enriched' not in s.attributes]
    evidence = {EVIDENCE_KEYS[v.kind.value]: v.storage_path for v in e.evidence
                if v.step_position is None and v.kind.value in EVIDENCE_KEYS}
    return {
        'id': e.id, 'project_id': e.project_id, 'run_id': e.run_id,
        'kind': attributes.get('type') or ('ui' if browser else 'api'),
        'name': attributes.get('case_name') or '', 'status': status_of(e.outcome),
        'started_at': e.started_at.isoformat(), 'finished_at': e.finished_at.isoformat() if e.finished_at else None,
        'executed_by': e.executed_by, 'error': e.error_message,
        'implementation_id': e.implementation_id, 'environment_id': e.environment_id,
        'workflow_id': attributes.get('suite_id'), 'workflow_name': attributes.get('suite_name'),
        'alias': attributes.get('alias'),
        'http_status': e.metrics.get('http_status'), 'duration_ms': e.metrics.get('duration_ms'),
        'network_error': bool(e.metrics.get('network_error')),
        'request': exchange.request if exchange else None, 'response': exchange.response if exchange else None,
        'enriched': list(exchange.attributes.get('enriched') or []) if exchange else [],
        'extracted': dict(exchange.extracted) if exchange else {},
        'assertions': [{'rule': v.rule, 'passed': v.passed, 'actual': v.actual} for v in e.evaluations
                       if v.kind.value == 'DETERMINISTIC'],
        'steps': browser, 'page': attributes.get('page'), 'evidence': evidence, 'children': [], 'draws': [],
        'snapshot': e.effective_configuration,
    }


def of_run(r: TestRun) -> dict:
    """A flow or suite run: its entries come from its summary (case_runs of a flow, item_runs of a suite)."""
    attributes = dict(r.attributes)
    kind = KINDS_OF_RUN.get(r.target_type.value, 'run')
    children = r.summary.get('case_runs') if kind == 'suite' else r.summary.get('item_runs')
    return {
        'id': r.id, 'project_id': r.project_id, 'run_id': r.id, 'kind': kind,
        'name': attributes.get('suite_name') or attributes.get('group_name') or '', 'status': status_of(r.outcome),
        'started_at': r.started_at.isoformat(), 'finished_at': r.finished_at.isoformat() if r.finished_at else None,
        'executed_by': r.requested_by, 'error': attributes.get('error') or '',
        'implementation_id': None, 'environment_id': r.environment_id,
        'workflow_id': r.target_id if kind == 'suite' else None, 'workflow_name': None, 'alias': None,
        'http_status': None, 'duration_ms': r.duration_ms, 'network_error': False, 'request': None, 'response': None, 'enriched': [],
        'extracted': {}, 'assertions': [], 'steps': [], 'evidence': {},
        'children': [dict(c) for c in (children or [])], 'draws': list(attributes.get('draws') or []), 'snapshot': {},
    }
