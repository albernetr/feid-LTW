"""What is left of the v1: where its data is, and how each of its records reads as the v2 one it becomes when it is migrated."""
import contextlib
import copy
import datetime as dt
import os
import re
import shutil
import sqlite3
import sys
import uuid
from pathlib import Path
from feid_quality.platform.config.data_dir import resolve_data_dir
from feid_quality.modules.execution import api as _execution   # the engine and its rules (E6.3a)

LEGACY_ROOT = Path.home() / '.local_test_workspace'


def app_dir():
    """Folder of the package: next to the .exe when frozen, otherwise the project root."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_root():
    """Portable mode: data lives in <package>/data. TEST_WORKSPACE_HOME overrides; a read-only package falls back to the user profile.
    Same resolution rule as LTW 2.0 (feid_quality.platform.config.data_dir), with the v1's own values."""
    return resolve_data_dir(override_env='TEST_WORKSPACE_HOME', portable_dir=app_dir() / 'data', fallback=LEGACY_ROOT)


ROOT = default_root()
DB = ROOT / 'workspace.sqlite3'
ARTIFACTS = ROOT / 'evidence'


def migrate_legacy_data():
    """One-time, non-destructive copy of a pre-1.0 workspace (~/.local_test_workspace) into the package data folder."""
    legacy_db = LEGACY_ROOT / 'workspace.sqlite3'
    if ROOT == LEGACY_ROOT or DB.exists() or not legacy_db.exists() or os.environ.get('TEST_WORKSPACE_HOME'):
        return False
    ROOT.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(legacy_db)) as source, contextlib.closing(sqlite3.connect(DB)) as target:
        source.backup(target)  # consistent copy even if WAL is active
    evidence = LEGACY_ROOT / 'evidence'
    if evidence.is_dir() and not ARTIFACTS.exists():
        shutil.copytree(evidence, ARTIFACTS)
    return True


def uid():
    return str(uuid.uuid4())


# --------------------------------------------------------------------------- standalone executable cases (E6.2b)
# A v1 'case' (API, UI or conversation) is a standalone TestImplementation with the same id.

_CASE_HTTP_KEYS = ('method', 'path', 'headers', 'query', 'variables', 'body', 'extract', 'assertions', 'timeout')
_CASE_UI_SETTINGS = ('timeout_ms', 'record_video', 'record_step_screenshots')
_CASE_KEYS = {'id', 'project_id', 'name', 'type', 'environment_id', 'tags', 'updated_at', 'steps', 'chat',
              *_CASE_HTTP_KEYS, *_CASE_UI_SETTINGS}


def case_parts(item):
    """A v1 case dict as the parts of an implementation: {title, steps, environment_id, tags, settings, attributes}.
    Whatever the case carried that has no field of its own (origin, notes, hints…) goes to the attributes."""
    if item.get('type') == 'ui':
        steps = [{'kind': 'UI', 'technical': dict(step)} for step in item.get('steps') or [] if isinstance(step, dict)]
        settings = {k: item[k] for k in _CASE_UI_SETTINGS if k in item}
    else:
        kind = 'CONVERSATION' if item.get('chat') else 'HTTP'
        technical = {k: item[k] for k in _CASE_HTTP_KEYS if k in item}
        if kind == 'CONVERSATION':
            technical['chat'] = item['chat']
        steps, settings = [{'kind': kind, 'technical': technical}], {}
    return {'title': (item.get('name') or '').strip(), 'steps': steps, 'environment_id': item.get('environment_id') or None,
            'tags': [t for t in (item.get('tags') or []) if isinstance(t, str)], 'settings': settings,
            'attributes': {k: v for k, v in item.items() if k not in _CASE_KEYS}}


# --------------------------------------------------------------------------- run history (E6.3a: execution)
# A v1 record of type api/ui (and a hand capture: screenshot/video) is a TestExecution; a record of type
# suite/suite_group is a TestRun of target WORKFLOW/SUITE. Every key the model does not name is kept in `attributes`.

RUN_RECORD_TYPES = ('suite', 'suite_group')
_OUTCOMES = {'passed': 'PASSED', 'failed': 'FAILED', 'error': 'ERROR', 'skipped': 'SKIPPED', 'cancelled': 'CANCELLED'}
_RUN_KEYS = {'id', 'project_id', 'started_at', 'finished_at', 'status', 'executed_by', 'case_runs', 'item_runs',
             'suite_id', 'group_id', 'parent_run_id'}


def _when(value):
    if not value:
        return None
    if not isinstance(value, dt.datetime):
        value = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)   # the v1 sometimes wrote it naive


def _trigger(executed_by):
    return {'scheduler': 'SCHEDULED', 'agent': 'AGENT'}.get(executed_by or '', 'MANUAL')


def _outcome_of(status):
    return _OUTCOMES.get(status)


def run_record_parts(item, implementation=None):
    """A v1 record of type api/ui/screenshot/video as the payload of execution.executions.record (no run): one rule,
    execution.execution_payload (CR-3)."""
    return _execution.execution_payload(
        item, implementation_version=implementation.version if implementation else None,
        specification_id=implementation.specification_id if implementation else None,
        specification_version=implementation.specification_version if implementation else None)


def run_parts(item, target_type=None):
    """A v1 record of type suite/suite_group (or the placeholder of one still going) as execution.runs.record."""
    kind = item.get('type')
    target_type = target_type or ('SUITE' if kind == 'suite_group' else 'WORKFLOW')
    status = item.get('status')
    started = _when(item.get('started_at')) or dt.datetime.now(dt.timezone.utc)
    finished = _when(item.get('finished_at'))
    summary = {k: item[k] for k in ('case_runs', 'item_runs') if k in item}
    return {'id': item['id'], 'trigger': _trigger(item.get('executed_by')), 'target_type': target_type,
            'target_id': item.get('suite_id') or item.get('group_id'), 'parent_run_id': item.get('parent_run_id'),
            'requested_by': item.get('executed_by'), 'execution_status': 'FINISHED' if status else 'RUNNING',
            'outcome': _outcome_of(status), 'started_at': started, 'finished_at': finished,
            'duration_ms': round((finished - started).total_seconds() * 1000, 2) if finished else None,
            'correlation_id': item.get('parent_run_id') or item['id'], 'summary': summary,
            'attributes': {k: v for k, v in item.items() if k not in _RUN_KEYS}}


# --------------------------------------------------------------------------- flows and suites (E6.3c-1)
# A v1 «Flujo» (table `suites`) is a materialization TestWorkflow and a v1 «Suite» (`suite_groups`) a test_design
# TestSuite, both with the same id. Every key the model does not name is kept in `attributes`.

V1_IMPLICIT_STEPS = 'v1_implicit_steps'   # a v1 flow saved with case_ids only: its steps are derived when read
_WORKFLOW_KEYS = {'id', 'name', 'project_id', 'environment_id', 'case_ids', 'steps', 'on_failure', 'retries',
                  'retry_delay_s', 'variables', 'seq_start', 'draws', 'updated_at'}
_SUITE_KEYS = {'id', 'name', 'project_id', 'environment_id', 'members', 'on_failure', 'updated_at'}
_MEMBER_TYPES = {'flow': 'WORKFLOW', 'case': 'IMPLEMENTATION'}


def workflow_parts(item, specification_id=None):
    """A v1 flow as the payload of materialization.workflows.create/update."""
    implicit = not item.get('steps')
    steps = suite_steps(item)
    attributes = {k: v for k, v in item.items() if k not in _WORKFLOW_KEYS}
    if implicit:
        attributes[V1_IMPLICIT_STEPS] = True
    return {'title': (item.get('name') or '').strip(), 'environment_id': item.get('environment_id') or None,
            'specification_id': specification_id,
            'on_failure': str(item.get('on_failure') or 'continue').upper(), 'retries': item.get('retries') or 0,
            'retry_delay_s': item.get('retry_delay_s') or 0, 'variables': item.get('variables') or {},
            'seq_start': item.get('seq_start'), 'draws': [{'alias': d['alias'], 'dataset': d['dataset']}
                                                         for d in item.get('draws') or []],
            'steps': [{'alias': s['alias'], 'implementation_id': s['case_id'],
                       'environment_id': s.get('environment_id') or None, 'enrich': s.get('enrich') or []}
                      for s in steps],
            'attributes': attributes}


def suite_parts(item):
    """A v1 suite (group of flows and cases) as the payload of test_design.suites.create/update."""
    return {'title': (item.get('name') or '').strip(), 'environment_id': item.get('environment_id') or None,
            'on_failure': str(item.get('on_failure') or 'continue').upper(),
            'members': [{'member_type': _MEMBER_TYPES.get(m.get('type'), str(m.get('type') or '')),
                         'member_id': m.get('id')} for m in item.get('members') or []],
            'attributes': {k: v for k, v in item.items() if k not in _SUITE_KEYS}}


# --------------------------------------------------------------------------- schedules (E6.3c-2)
# A v1 schedule is an execution Schedule with the same id; `suite_id` (the flow) is its workflow.

_SCHEDULE_KEYS = {'id', 'suite_id', 'project_id', 'frequency', 'time', 'timezone', 'weekday', 'enabled',
                  'missed_policy', 'run_at', 'interval_minutes', 'next_run_at', 'last_trigger_at', 'last_missed_at',
                  'last_outcome', 'updated_at'}
_SCHEDULE_TIMES = ('next_run_at', 'last_trigger_at', 'last_missed_at')


def schedule_parts(item):
    """A v1 schedule as the payload of execution.schedules.create/update."""
    parts = {'workflow_id': item.get('suite_id'), 'frequency': item.get('frequency'), 'time': item.get('time'),
             'weekday': int(item.get('weekday') or 0), 'run_at': item.get('run_at') or None,
             'interval_minutes': item.get('interval_minutes') or None, 'timezone': item.get('timezone') or 'UTC',
             'enabled': bool(item.get('enabled')), 'missed_policy': item.get('missed_policy') or 'run_once',
             'last_outcome': item.get('last_outcome') or '',
             'attributes': {k: v for k, v in item.items() if k not in _SCHEDULE_KEYS}}
    for key in _SCHEDULE_TIMES:
        parts[key] = _when(item.get(key))
    return parts


def _case_title(case_id):
    """Of a case already migrated."""
    from . import v2_bridge
    from feid_quality.modules.materialization import api as materialization
    with v2_bridge.reading() as connection:
        found = materialization.get_implementation(connection, case_id) if case_id else None
    return found.title if found else ''


def suite_steps(suite):
    """The suite's ordered steps. Suites saved without explicit steps get one default step per case."""
    if suite.get('steps'):
        return copy.deepcopy(suite['steps'])
    taken, steps = [], []
    for case_id in suite.get('case_ids', []):
        alias = slugify_alias(_case_title(case_id) or 'paso', taken)
        taken.append(alias)
        steps.append({'case_id': case_id, 'alias': alias, 'environment_id': None, 'enrich': []})
    return steps


# --------------------------------------------------------------------------- modules, components, environments (CR-5 to CR-7)
# A v1 «módulo» (module_groups) is a TestItem of kind SYSTEM and a «componente» (modules) one of kind COMPONENT,
# with the same id; a v1 environment is an execution Environment with the same id. Every key the model does not
# name travels in `definition` / `attributes`.

ITEM_KINDS = {'module_groups': 'SYSTEM', 'modules': 'COMPONENT'}
_RECORD_KEYS = {'id', 'project_id', 'updated_at'}
_ENVIRONMENT_FIELDS = ('name', 'base_url', 'ui_base_url', 'variables', 'auth')


def item_parts(item):
    """A v1 module/component as the fields of a TestItem."""
    rest = {k: copy.deepcopy(v) for k, v in item.items() if k not in _RECORD_KEYS | {'name', 'description'}}
    return {'name': (item.get('name') or '').strip(), 'description': item.get('description') or '', 'definition': rest}


def environment_parts(item):
    """A v1 environment as the fields of an Environment."""
    rest = {k: copy.deepcopy(v) for k, v in item.items() if k not in _RECORD_KEYS | set(_ENVIRONMENT_FIELDS)}
    variables = item.get('variables') or {}
    if not isinstance(variables, dict):
        rest['variables_v1'] = variables
        variables = {}
    return {'name': (item.get('name') or '').strip(), 'base_url': item.get('base_url') or '',
            'ui_base_url': item.get('ui_base_url') or '', 'variables': copy.deepcopy(variables),
            'auth': copy.deepcopy(item.get('auth') or {}), 'attributes': rest}


def feature_parts(item):
    """A v1 feature as the fields of a Feature."""
    return {'name': item.get('name') or '', 'description': item.get('description') or '',
            'external_ref': item.get('external_ref') or ''}


def slugify_alias(name, taken=()):
    base = re.sub(r'[^A-Za-z0-9_]+', '_', (name or 'paso').strip()).strip('_') or 'paso'
    if base[0].isdigit():
        base = 'p_' + base
    base = base[:36]
    alias, number = base, 2
    while alias in taken:
        alias, number = f'{base}_{number}', number + 1
    return alias
