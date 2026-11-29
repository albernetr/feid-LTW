"""One run of a test as an execution (CR-3): the fields the HTTP and UI engines answer (status, request, response,
assertions, steps, evidence files…) turned into what `execution.executions.record` stores — or what the detail of an
unsaved try shows. Ids of steps, evaluations and evidence are derived from the execution's id, so the same run always
gives the same execution."""
from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path
from typing import Callable

OUTCOMES = {'passed': 'PASSED', 'failed': 'FAILED', 'error': 'ERROR', 'skipped': 'SKIPPED', 'cancelled': 'CANCELLED'}
EVIDENCE_KINDS = {'screenshot': ('SCREENSHOT', 'image/png'), 'trace': ('TRACE', 'application/zip'),
                  'video': ('VIDEO', 'video/webm')}
EXECUTION_KEYS = {'id', 'case_id', 'started_at', 'finished_at', 'environment_id', 'project_id', 'case_snapshot',
                  'status', 'error', 'executed_by', 'step_index', 'assertions', 'request', 'response', 'extracted',
                  'enriched', 'http_status', 'duration_ms', 'error_type', 'network_error', 'steps', 'screenshot',
                  'trace', 'video'}
METRIC_KEYS = ('http_status', 'duration_ms', 'error_type', 'network_error')

FileSize = Callable[[str], 'int | None']


def when(value) -> dt.datetime | None:
    if not value:
        return None
    if not isinstance(value, dt.datetime):
        value = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)


def _evidence(name: str, kind_key: str, file_size: FileSize, step_position: int | None = None) -> dict:
    kind, media_type = EVIDENCE_KINDS[kind_key]
    return {'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{name}:{step_position}')), 'kind': kind,
            'storage_path': Path(name).name, 'media_type': media_type, 'step_position': step_position,
            'size_bytes': file_size(Path(name).name)}


def build(item: dict, file_size: FileSize, *, implementation_version: int | None = None,
          specification_id: str | None = None, specification_version: int | None = None) -> dict:
    """`item`: one run as the engines answer it ({id, status, request, response, assertions, steps, case_id,
    case_snapshot, environment_id, executed_by, started_at, finished_at, …}). `file_size`: the size of an evidence
    file by its name, or None when it is not there."""
    status = item.get('status')
    execution_id = item['id']
    steps, evaluations, evidence = [], [], []
    if item.get('request') is not None or item.get('response') is not None:
        steps.append({'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{execution_id}:step:0')), 'position': 0,
                      'outcome': OUTCOMES.get(status), 'request': item.get('request'), 'response': item.get('response'),
                      'extracted': item.get('extracted') or {}, 'duration_ms': item.get('duration_ms'),
                      'attributes': {'enriched': item.get('enriched') or []}})
    for index, result in enumerate(item.get('assertions') or []):
        evaluations.append({'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{execution_id}:evaluation:{index}')),
                            'position': index, 'step_position': 0 if steps else None, 'rule': result.get('rule') or {},
                            'passed': bool(result.get('passed')), 'actual': result.get('actual')})
    for index, step in enumerate(item.get('steps') or []):   # a browser test: one entry per action
        position = step.get('index', index) if isinstance(step.get('index'), int) else index
        steps.append({'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{execution_id}:step:{index}')), 'position': position,
                      'outcome': 'PASSED' if step.get('passed') else 'FAILED', 'attributes': dict(step)})
        if step.get('screenshot'):
            evidence.append(_evidence(step['screenshot'], 'screenshot', file_size, position))
    for key in EVIDENCE_KINDS:
        if item.get(key):
            evidence.append(_evidence(item[key], key, file_size))
    started = when(item.get('started_at')) or dt.datetime.now(dt.timezone.utc)
    finished = when(item.get('finished_at'))
    duration = item.get('duration_ms')
    if duration is None and finished:
        duration = round((finished - started).total_seconds() * 1000, 2)
    return {
        'id': execution_id, 'run_id': execution_id, 'execution_status': 'FINISHED' if status else 'RUNNING',
        'outcome': OUTCOMES.get(status), 'started_at': started, 'finished_at': finished, 'duration_ms': duration,
        'implementation_id': item.get('case_id'), 'implementation_version': implementation_version,
        'specification_id': specification_id, 'specification_version': specification_version,
        'environment_id': item.get('environment_id'), 'executed_by': item.get('executed_by'),
        'position': item.get('step_index') if isinstance(item.get('step_index'), int) else None,
        'effective_configuration': item.get('case_snapshot') or {}, 'error_message': item.get('error') or '',
        'metrics': {k: item[k] for k in METRIC_KEYS if k in item},
        'attributes': {k: v for k, v in item.items() if k not in EXECUTION_KEYS},
        'steps': steps, 'evaluations': evaluations, 'evidence': evidence}
