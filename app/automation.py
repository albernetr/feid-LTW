"""Local suite runner, Playwright UI cases and persistent schedule dispatch."""
import datetime as dt
import json
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from feid_quality.modules.execution import api as _execution
from feid_quality.modules.materialization import api as _materialization
from feid_quality.shared_kernel.errors import DomainError

from . import core, logs
from feid_quality.modules.execution.infrastructure import recorder

recorder.set_data_folder(lambda: core.ROOT)

# The step vocabulary lives in materialization and the engine in execution (E6.3b); these names stay for the v1.
LOCATOR_KINDS = _materialization.LOCATOR_KINDS
STEP_ACTIONS = _materialization.STEP_ACTIONS
validate_steps = _materialization.ui_steps_problems
build_locator = _execution.build_locator
_resolve_url = _execution.resolve_url
_use_system_browsers = _execution.use_system_browsers


NOT_FOUND_MARKERS = ('404', 'página no encontrada', 'pagina no encontrada', 'page not found', 'not found', 'no encontrada', 'no existe', 'no fue encontrada')


def check_view(url, timeout_ms=10000):
    """Carga una vista con un navegador real (headless), como la vería alguien de verdad — a diferencia de
    una comprobación HTTP sola: una SPA con ruteo del lado del cliente normalmente responde 200 para
    cualquier ruta (sirve siempre el mismo `index.html`) aunque la app renderice un «página no encontrada».
    Heurístico: busca indicios de «no encontrado» en el título y el texto visible de la página."""
    _use_system_browsers()
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_default_timeout(timeout_ms)
                response = page.goto(url, wait_until='networkidle')
                status = response.status if response else None
                title = page.title() or ''
                try:
                    body_text = page.inner_text('body')[:3000]
                except Exception:
                    body_text = ''
                haystack = (title + ' ' + body_text).lower()
                looks_missing = any(marker in haystack for marker in NOT_FOUND_MARKERS)
                ok = bool(status) and status < 400 and not looks_missing
                if looks_missing:
                    detail = 'La página muestra un estado de «no encontrado»'
                elif not ok:
                    detail = f'HTTP {status}' if status else 'No se pudo cargar'
                else:
                    detail = f'Carga correctamente (HTTP {status})'
                return {'ok': ok, 'status': status, 'looks_missing': looks_missing, 'title': title[:120], 'detail': detail}
            finally:
                browser.close()
    except Exception as exc:
        return {'ok': False, 'status': None, 'looks_missing': False, 'title': '', 'detail': str(exc)}


def discover_views(base_url, start_path=None, max_pages=15, timeout_ms=8000, on_progress=None):
    """Encuentra vistas reales navegando el sitio con un navegador real: parte de base_url (o de `start_path`,
    para acotar el rastreo a una sección como «/admin» en vez de todo el sitio), sigue los enlaces ya
    renderizados (después de que el JS corrió, así que funciona con ruteo del lado del cliente) que apunten
    al mismo origen, y recoge ruta + título por cada página nueva. Acotado por `max_pages` para que sea
    rápido y no termine rastreando un sitio entero sin querer; subir ese límite permite un escaneo completo."""
    _use_system_browsers()
    from playwright.sync_api import sync_playwright
    parsed_base = urlparse(base_url)
    origin = f'{parsed_base.scheme}://{parsed_base.netloc}'
    start_path = start_path.strip() if start_path and start_path.strip() else (parsed_base.path or '/')
    if not start_path.startswith('/'):
        start_path = '/' + start_path
    seen = {start_path}
    queue = [start_path]
    found = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_default_timeout(timeout_ms)
                while queue and len(found) < max_pages:
                    path = queue.pop(0)
                    try:
                        page.goto(origin + path, wait_until='networkidle')
                    except Exception:
                        continue
                    found.append({'path': path, 'title': (page.title() or '')[:120]})
                    if on_progress:
                        on_progress(len(found))
                    try:
                        hrefs = page.eval_on_selector_all('a[href]', 'els => els.map(e => e.getAttribute("href"))')
                    except Exception:
                        hrefs = []
                    for href in hrefs or []:
                        if not href or href.startswith(('#', 'mailto:', 'tel:', 'javascript:')):
                            continue
                        absolute = urljoin(origin + path, href)
                        parsed = urlparse(absolute)
                        if f'{parsed.scheme}://{parsed.netloc}' != origin:
                            continue
                        norm_path = parsed.path or '/'
                        if norm_path in seen:
                            continue
                        seen.add(norm_path)
                        queue.append(norm_path)
            finally:
                browser.close()
        return {'ok': True, 'detail': f'{len(found)} vista(s) encontradas', 'views': found}
    except Exception as exc:
        return {'ok': False, 'detail': str(exc), 'views': []}


class _McpDriver:
    """Modo «Extensión de Chrome (MCP)»: habla con el puente que abrió Ambientes → «Extensión de Chrome (MCP)»
    (ver mcp_bridge.py) en vez de con la API de Playwright — mismo contrato que el driver de Playwright, para que
    show_run/evidence_report no necesiten saber cuál de los dos modos corrió. Sigue en la v1 con el puente."""

    def run(self, execution_id, steps, base, hosts, settings, environment, record):
        from feid_quality.modules.execution.infrastructure import mcp_driver as mcp_steps
        from feid_quality.platform.mcp import bridge as mcp_bridge, client as mcp_client
        port = environment.get('ui_mcp_port') or mcp_bridge.DEFAULT_MCP_PORT
        try:
            session = mcp_client.MCPSession(port)
            session.initialize()
        except Exception as exc:
            record['status'] = 'failed'
            record['error'] = (f'No se pudo conectar al puente MCP (puerto {port}): abrilo primero desde Ambientes → '
                               f'«Extensión de Chrome (MCP)». ({type(exc).__name__}: {exc})')[:700]
            return
        try:
            mcp_steps.run_mcp_steps(session, steps, base, hosts, settings.get('timeout_ms', 10000), record['steps'])
            record['status'] = 'passed'
        except Exception as exc:
            if record['steps']:
                record['steps'][-1]['passed'] = False
            record['status'] = 'failed'
            record['error'] = f'{type(exc).__name__}: {str(exc)}'[:700]
        shot = core.ARTIFACTS / (execution_id + '.png')
        try:
            mcp_steps.capture_screenshot(session, shot)
            record['screenshot'] = shot.name
        except Exception:
            pass


def _ui_driver(mode):
    if mode == 'mcp':
        return _McpDriver()
    return _execution.PlaywrightDriver(lambda: core.ARTIFACTS, core.get_ui_session, live=mode == 'live',
                                       live_port=recorder.DEFAULT_LIVE_PORT)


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


# --------------------------------------------------------------------------- suites

def new_cancel_token():
    return threading.Event()


def _run_case(case, environment, variables, context=None, enrich=None, meta=None):
    if case.get('type') == 'ui':
        return execute_ui(case, environment, variables, meta=meta)
    return core.execute_api(case, environment, variables, context=context, enrich=enrich, meta=meta)


# --------------------------------------------------------------------------- flows and suites
# The orchestrator lives in execution (E6.3c-2); these build its plans from the v1 records and keep the names.

def workflow_plan(suite):
    steps = tuple(_execution.WorkflowStepPlan(alias=s['alias'], implementation_id=s['case_id'],
                                              environment_id=s.get('environment_id') or None,
                                              enrich=tuple(s.get('enrich') or ()))
                  for s in core.suite_steps(suite))
    return _execution.WorkflowPlan(
        id=suite['id'], name=suite.get('name', ''), project_id=suite.get('project_id'),
        environment_id=suite.get('environment_id'), steps=steps, on_failure=suite.get('on_failure', 'continue'),
        retries=int(suite.get('retries', 0)), retry_delay_s=float(suite.get('retry_delay_s', 0)),
        variables=dict(suite.get('variables') or {}),
        draws=tuple((d['alias'], d['dataset']) for d in suite.get('draws') or []), seq_start=suite.get('seq_start'))


def suite_plan(group):
    return _execution.SuitePlan(
        id=group['id'], name=group.get('name', ''), project_id=group.get('project_id'),
        environment_id=group.get('environment_id') or None, on_failure=group.get('on_failure') or 'continue',
        members=tuple(_execution.SuiteMemberPlan(m['type'], m['id']) for m in core.suite_group_members(group)))


def _workflow_of(suite_id):
    suite = core.get('suites', suite_id)
    return workflow_plan(suite) if suite else None


def orchestrator_ports():
    """The orchestrator's ports over the v1, looked up on every call so tests can patch them."""
    return _execution.OrchestratorPorts(
        implementation=lambda i: core.get('cases', i), environment=lambda i: core.get('environments', i),
        workflow=_workflow_of, run_step=lambda *args: _run_case(*args),
        draw=lambda dataset, project_id: core.dataset_sample(dataset, project_id),
        recorded_context=lambda steps: core.history_context(steps), record=lambda record: core.save('runs', record),
        new_id=core.uid, now=core.now, sleep=lambda seconds: time.sleep(seconds), log=logs.event)


def execute_suite(suite, cancel=None, on_progress=None, only_aliases=None, executed_by=None, parent_run_id=None):
    """Runs a flow: its steps in order with shared variables, retries, failure policy and cooperative cancel. With
    `only_aliases`, every OTHER step is skipped (its last recorded answer still feeds the context): a partial retest.
    `executed_by` (a users.id, or one of core.AUTH_SENTINELS) is stamped on the run and on every step's own run."""
    return _execution.run_workflow(workflow_plan(suite), orchestrator_ports(), cancel=cancel, on_progress=on_progress,
                                   only_aliases=only_aliases, executed_by=executed_by, parent_run_id=parent_run_id)


def execute_suite_group(group, cancel=None, on_progress=None, executed_by=None):
    """Runs a Suite (group): each Flow whole, each loose Case once against the group's environment; one combined
    run of type 'suite_group' with the flows' runs inside it."""
    return _execution.run_suite(suite_plan(group), orchestrator_ports(), cancel=cancel, on_progress=on_progress,
                                executed_by=executed_by)


def execute_suite_many(suite, count, cancel=None, on_run=None, executed_by=None):
    """The same flow `count` times in a row; each run draws its data again. Nothing else is saved."""
    return _execution.run_many(lambda: execute_suite(suite, cancel=cancel, executed_by=executed_by), count,
                               cancel=cancel, on_run=on_run)


def execute_suites(suite_ids, cancel=None, on_run=None, executed_by=None):
    """Each Flow of `suite_ids`, in that order, once: «Ejecutar todos» and «Ejecutar seleccionados» alike."""
    def one(suite_id):
        suite = core.get('suites', suite_id)
        return execute_suite(suite, cancel=cancel, executed_by=executed_by) if suite else None
    return _execution.run_each(list(suite_ids), one, cancel=cancel, on_run=on_run)


def execute_suite_groups(group_ids, cancel=None, on_run=None, executed_by=None):
    """Like execute_suites, for Suites (groups)."""
    def one(group_id):
        group = core.get('suite_groups', group_id)
        return execute_suite_group(group, cancel=cancel, executed_by=executed_by) if group else None
    return _execution.run_each(list(group_ids), one, cancel=cancel, on_run=on_run)


# --------------------------------------------------------------------------- schedules (execution, E6.3c-2)

FREQUENCIES = _execution.FREQUENCY_LABELS
MISSED_POLICIES = _execution.MISSED_POLICY_LABELS


def _as_value_error(call):
    try:
        return call()
    except DomainError as exc:
        raise ValueError(str(exc)) from exc


def next_due(schedule, from_time=None):
    """Next UTC instant for the schedule (ISO text); wall time evaluated in its IANA timezone."""
    return _as_value_error(lambda: _execution.next_due(
        schedule.get('frequency'), schedule.get('timezone') or 'UTC', time=schedule.get('time'),
        weekday=int(schedule.get('weekday') or 0), run_at=schedule.get('run_at'),
        interval_minutes=schedule.get('interval_minutes'), from_time=from_time).isoformat())


def create_schedule(suite_id, frequency, at='00:00', timezone='UTC', weekday=0, *, run_at=None,
                    interval_minutes=None, missed_policy='run_once'):
    suite = core.get('suites', suite_id)
    if suite is None:
        raise ValueError('Suite inexistente')
    if missed_policy not in MISSED_POLICIES:
        raise ValueError('Política de ejecuciones perdidas inválida')
    item = {'suite_id': suite_id, 'project_id': suite.get('project_id'), 'frequency': frequency, 'time': at,
            'timezone': timezone, 'weekday': weekday, 'enabled': True, 'missed_policy': missed_policy}
    if run_at:
        item['run_at'] = run_at
    if interval_minutes:
        item['interval_minutes'] = int(interval_minutes)
    item['next_run_at'] = next_due(item)
    return core.save('schedules', item)


def describe_schedule(item):
    frequency = item.get('frequency')
    if frequency == 'interval':
        return f'Cada {item.get("interval_minutes")} min'
    if frequency == 'once':
        return f'Una vez: {item.get("run_at")} ({item.get("timezone")})'
    return f'{FREQUENCIES.get(frequency, frequency)} {item.get("time")} ({item.get("timezone")})'


def _advance(schedule, **changes):
    core._v2().invoke('execution.schedules.update', {'schedule_id': schedule.id, **changes},
                      project_id=schedule.project_id)


def _run_scheduled(workflow_id):
    suite = core.get('suites', workflow_id)
    return execute_suite(suite, executed_by='scheduler') if suite else None


def dispatch_due(now_utc=None, grace_seconds=120):
    """Call from ONE local scheduler process. Missed runs follow the schedule's policy (execution.dispatch_due)."""
    with core._v2().reading() as connection:
        schedules = _execution.list_schedules(connection)
    ports = _execution.DispatchPorts(
        advance=_advance, project_disabled=lambda pid: bool((core.get_project(pid) or {}).get('disabled')),
        run=_run_scheduled, now=lambda: dt.datetime.now(dt.timezone.utc), log=logs.event)
    return _execution.dispatch_due(schedules, ports, now_utc=now_utc, grace_seconds=grace_seconds)


SchedulerLockError = _execution.SchedulerLockError


class SchedulerLock(_execution.SchedulerLock):
    """Single scheduler per workspace (the v1 data folder)."""

    def __init__(self):
        super().__init__(core.ROOT)


def scheduler_active():
    """True when a live scheduler holds the lock (used by the UI)."""
    return _execution.scheduler_active(core.ROOT)


def serve_scheduler(interval=30, should_stop=None):
    core.initialize()
    lock = SchedulerLock().acquire()
    logs.event('scheduler.started', pid=os.getpid())
    try:
        while not (should_stop and should_stop()):
            lock.heartbeat()
            dispatch_due(grace_seconds=max(120, interval * 2))
            time.sleep(interval)
    finally:
        lock.release()
        logs.event('scheduler.stopped')
