"""Playwright UI cases, as the v1 screens still run them."""
from feid_quality.modules.execution import api as _execution
from feid_quality.modules.materialization import api as _materialization

from . import core, logs

# The step vocabulary lives in materialization and the engine in execution (E6.3b); these names stay for the v1.
STEP_ACTIONS = _materialization.STEP_ACTIONS
validate_steps = _materialization.ui_steps_problems


def _ui_driver(mode):
    """One rule: execution.ui_driver (CR-3)."""
    return _execution.ui_driver(mode, lambda environment_id: _execution.ui_session(core.secret_get, environment_id))


def ui_ports():
    """The browser engine's ports over the v1, looked up on every call so tests can patch them."""
    return _execution.UiPorts(driver_for=_ui_driver, resolve_secret=lambda name: core.secret_get(name),
                              validate_steps=lambda steps: validate_steps(steps))


def execute_ui(case, environment, variables=None, meta=None, persist=True):
    """Execute declarative UI steps; browser is isolated per case. Keeps screenshot (always) and trace (on failure).
    `meta` (e.g. {'suite_id':, 'alias':, 'executed_by':}) is mixed straight into the run, same as core.execute_api.
    The engine is execution.run_ui (E6.3b); this keeps the v1 record and enters it in the history."""
    run = {'id': core.uid(), 'case_id': case['id'], 'case_name': case.get('name', ''), 'type': 'ui',
           'project_id': case.get('project_id'), 'case_snapshot': case, 'environment_id': environment['id'],
           'started_at': core.now(), 'steps': [], **(meta or {})}
    settings = {key: case[key] for key in ('timeout_ms', 'record_video', 'record_step_screenshots') if key in case}
    outcome = _execution.run_ui(run['id'], case.get('steps', []), environment, settings, ui_ports(),
                                variables=variables)
    run.update(outcome.fields)
    run = core.scrub(run, outcome.secrets_used)
    run['finished_at'] = core.now()
    logs.event('run.finished', run_id=run['id'], case=run['case_name'], status=run['status'], type='ui',
               persisted=persist)
    return core.save('runs', run) if persist else run   # persist=False: a workbench try (exploration)
