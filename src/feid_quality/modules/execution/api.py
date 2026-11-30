"""Public facade of `execution`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from feid_quality.shared_kernel import stored as _stored

from .application import records as _records
from .application.http_engine import HttpOutcome, HttpPorts, HttpSender, HttpTransport, run_http
from .application.records import standalone_run, with_run
from .application.ui_engine import UiDriver, UiOutcome, UiPorts, run_ui
from .domain.enrichment import STEP_REF, EnrichmentError, apply_enrichment, describe_enrichment, resolve_source
from .domain.evaluation import JSON_TYPES, check_assertions, run_extractions
from .domain.execution import (
    Evaluation, EvaluationKind, Evidence, EvidenceKind, ExecutionStatus, Outcome, RunTrigger, StepExecution,
    TargetType, TestExecution, TestRun)
from .domain.http import Headers, HttpRequest, HttpResponse, TransportFailure
from .domain.json_paths import PathError, extract_path, json_diff, prune_schema_path, remove_path, set_path, tokens
from .domain.ui import allowed_hosts, resolve_url, ui_base
from .domain.variables import SENSITIVE_HEADERS, VAR_RE, find_unresolved, redact_headers, scrub, substitute
from .infrastructure.http_transport import HttpxTransport
from .infrastructure.playwright_driver import PlaywrightDriver, build_locator, use_system_browsers
from .infrastructure.persistence.execution_repository import SqlExecutionRepository

__all__ = [
    'run_http', 'HttpPorts', 'HttpOutcome', 'HttpTransport', 'HttpSender', 'HttpxTransport',
    'HttpRequest', 'HttpResponse', 'Headers', 'TransportFailure',
    'check_assertions', 'run_extractions', 'JSON_TYPES',
    'apply_enrichment', 'resolve_source', 'describe_enrichment', 'EnrichmentError', 'STEP_REF',
    'PathError', 'extract_path', 'set_path', 'remove_path', 'json_diff', 'prune_schema_path', 'tokens',
    'substitute', 'find_unresolved', 'scrub', 'redact_headers', 'VAR_RE', 'SENSITIVE_HEADERS',
    'TestRun', 'TestExecution', 'StepExecution', 'Evaluation', 'Evidence', 'RunTrigger', 'TargetType',
    'ExecutionStatus', 'Outcome', 'EvaluationKind', 'EvidenceKind', 'standalone_run', 'with_run',
    'get_run', 'list_runs', 'get_execution', 'list_executions', 'record_run', 'record_execution',
    'delete_for_project',
    'run_ui', 'UiPorts', 'UiDriver', 'UiOutcome', 'PlaywrightDriver', 'build_locator', 'use_system_browsers',
    'resolve_url', 'allowed_hosts', 'ui_base',
]


def get_run(connection: Connection, run_id: str) -> TestRun | None:
    return SqlExecutionRepository(connection).get_run(run_id)


def list_runs(connection: Connection, project_id: str | None = None) -> list[TestRun]:
    return SqlExecutionRepository(connection).list_runs(project_id)


def get_execution(connection: Connection, execution_id: str) -> TestExecution | None:
    return SqlExecutionRepository(connection).get_execution(execution_id)


def list_executions(connection: Connection, project_id: str | None = None,
                    run_id: str | None = None) -> list[TestExecution]:
    return SqlExecutionRepository(connection).list_executions(project_id, run_id)


def record_run(connection: Connection, run: TestRun) -> TestRun:
    return _records.record_run(SqlExecutionRepository(connection), run)


def record_execution(connection: Connection, execution: TestExecution, run: TestRun | None = None) -> TestExecution:
    return _records.record_execution(SqlExecutionRepository(connection), execution, run)


def delete_for_project(connection: Connection, project_id: str) -> int:
    return SqlExecutionRepository(connection).delete_for_project(project_id)


# --------------------------------------------------------------------------- the history, as a list (CR-21)
from .application import history as _history  # noqa: E402
from .application.history import Entry as HistoryEntry, Purge, Retention  # noqa: E402
from .infrastructure.persistence.history_repository import SqlHistoryRepository  # noqa: E402

__all__ += ['HistoryEntry', 'Purge', 'Retention', 'find_history', 'plan_purge', 'purge_history']


def find_history(connection: Connection, project_id: str | None, **filters) -> tuple[list[HistoryEntry], int, int]:
    """(that page, how many match, how many there are)."""
    return _history.find(SqlHistoryRepository(connection), project_id, **filters)


def plan_purge(connection: Connection, retention: Retention, project_id: str | None, *, now: dt.datetime,
               protected_executions: set[str]) -> list[Purge]:
    """What the retention would remove, project by project."""
    return _history.plan_purge(SqlHistoryRepository(connection), retention, project_id, now=now,
                               protected_executions=protected_executions)


def purge_history(connection: Connection, planned: list[Purge]) -> None:
    _history.purge(SqlHistoryRepository(connection), planned)


# --------------------------------------------------------------------------- orchestration and schedules (E6.3c-2)
from .application import schedules as _schedules  # noqa: E402
from .application.orchestrator import (  # noqa: E402
    RUNNING, OrchestratorPorts, SuiteMemberPlan, SuitePlan, WorkflowPlan, WorkflowStepPlan, advance, recorded_answer,
    run_each, run_fields, run_many, run_suite, run_workflow, start_suite, start_workflow)
from .domain.schedule import (  # noqa: E402
    FREQUENCY_LABELS, MISSED_POLICY_LABELS, WEEKDAYS, Frequency, MissedPolicy, Schedule, next_due)
from .infrastructure.persistence.schedule_repository import SqlScheduleRepository  # noqa: E402
from .infrastructure.scheduler_lock import SchedulerLock, SchedulerLockError, scheduler_active  # noqa: E402

__all__ += [
    'WorkflowPlan', 'WorkflowStepPlan', 'SuitePlan', 'SuiteMemberPlan', 'OrchestratorPorts', 'run_workflow',
    'run_suite', 'run_many', 'run_each', 'start_workflow', 'start_suite', 'advance', 'run_fields', 'recorded_answer',
    'RUNNING', 'Schedule', 'Frequency', 'MissedPolicy', 'FREQUENCY_LABELS',
    'MISSED_POLICY_LABELS', 'WEEKDAYS', 'next_due', 'set_schedule_enabled', 'take_due_schedule', 'report_schedule', 'SchedulerLock', 'SchedulerLockError',
    'scheduler_active', 'get_schedule', 'list_schedules', 'create_schedule', 'update_schedule', 'delete_schedule',
    'delete_schedules_for_project', 'migrate_schedule',
]


def get_schedule(connection: Connection, schedule_id: str) -> Schedule | None:
    return SqlScheduleRepository(connection).get(schedule_id)


def list_schedules(connection: Connection, project_id: str | None = None) -> list[Schedule]:
    """Newest first; every project's when `project_id` is None (the scheduler serves them all)."""
    return SqlScheduleRepository(connection).list(project_id)


def create_schedule(connection: Connection, **fields) -> Schedule:
    return _schedules.create(SqlScheduleRepository(connection), **fields)


def update_schedule(connection: Connection, schedule_id: str, **fields) -> Schedule:
    return _schedules.update(SqlScheduleRepository(connection), schedule_id, **fields)


def set_schedule_enabled(connection: Connection, schedule_id: str, enabled: bool, **fields) -> Schedule:
    return _schedules.set_enabled(SqlScheduleRepository(connection), schedule_id, enabled, **fields)


def take_due_schedule(connection: Connection, **fields) -> tuple[Schedule, bool, bool] | None:
    return _schedules.take_due(SqlScheduleRepository(connection), **fields)


def report_schedule(connection: Connection, schedule_id: str, outcome: str) -> Schedule | None:
    return _schedules.report(SqlScheduleRepository(connection), schedule_id, outcome)


def put_schedule(connection: Connection, schedule: Schedule) -> None:
    """One that comes from another installation (a package): added, or replacing the one with its id."""
    _stored.put(SqlScheduleRepository(connection), schedule)


def delete_schedule(connection: Connection, schedule_id: str) -> Schedule:
    return _schedules.delete(SqlScheduleRepository(connection), schedule_id)


def delete_schedules_for_project(connection: Connection, project_id: str) -> list[Schedule]:
    return _schedules.delete_for_project(SqlScheduleRepository(connection), project_id)


def migrate_schedule(connection: Connection, schedule: Schedule) -> str:
    return _schedules.migrate(SqlScheduleRepository(connection), schedule)


# --------------------------------------------------------------------------- the executive status report (CR-2)

from .application import health_report, status_report  # noqa: E402,F401  (build, summary_text, RANGES, RAG_COLOR…)


# --------------------------------------------------------------------------- environments (CR-7)

from .domain.environment import Environment  # noqa: E402
from .application import environments as _environment_cases  # noqa: E402
from .infrastructure.persistence import environment_repository as _environments  # noqa: E402


def get_environment(connection: Connection, environment_id: str) -> Environment | None:
    return _environments.SqlEnvironmentRepository(connection).get(environment_id)


def list_environments(connection: Connection, project_id: str | None = None) -> list[Environment]:
    """Newest first."""
    return _environments.SqlEnvironmentRepository(connection).list(project_id)


def create_environment(connection: Connection, **fields) -> Environment:
    return _environment_cases.create(_environments.SqlEnvironmentRepository(connection), **fields)


def update_environment(connection: Connection, environment_id: str, **fields) -> Environment:
    return _environment_cases.change(_environments.SqlEnvironmentRepository(connection), environment_id, **fields)


def put_environment(connection: Connection, environment: Environment) -> None:
    """One that comes from another installation (a package): added, or replacing the one with its id."""
    _stored.put(_environments.SqlEnvironmentRepository(connection), environment)


def delete_environment(connection: Connection, environment_id: str) -> Environment:
    repo = _environments.SqlEnvironmentRepository(connection)
    found = repo.get(environment_id)
    if found is None:
        from feid_quality.shared_kernel.errors import NotFound
        raise NotFound('Ambiente inexistente', environment_id=environment_id)
    repo.delete(environment_id)
    return found


def delete_environments_for_project(connection: Connection, project_id: str) -> int:
    return _environments.SqlEnvironmentRepository(connection).delete_for_project(project_id)


# --------------------------------------------------------------------------- datasets (CR-19)
from .application import datasets as _datasets  # noqa: E402
from .application.datasets import MAX_DATASET_BYTES, parse_dataset_file  # noqa: E402
from .domain.dataset import Dataset, DatasetRow, name_key as dataset_name_key  # noqa: E402
from .infrastructure.persistence.dataset_repository import SqlDatasetRepository as _SqlDatasets  # noqa: E402

__all__ += ['Dataset', 'DatasetRow', 'MAX_DATASET_BYTES', 'parse_dataset_file', 'dataset_name_key', 'require_dataset',
            'find_dataset', 'list_datasets', 'dataset_rows', 'create_dataset', 'update_dataset', 'delete_dataset',
            'delete_datasets_for_project', 'random_dataset_row']


def require_dataset(connection: Connection, dataset_id: str, *, project_id: str) -> Dataset:
    return _datasets.require(_SqlDatasets(connection), project_id, dataset_id)


def find_dataset(connection: Connection, project_id: str, name: str) -> Dataset | None:
    """By name, ignoring capitalization."""
    return _SqlDatasets(connection).find_by_name(project_id, name)


def list_datasets(connection: Connection, project_id: str | None = None) -> list[Dataset]:
    """Newest first, without their rows; without a project, all of them."""
    return _SqlDatasets(connection).list(project_id)


def dataset_rows(connection: Connection, dataset_id: str) -> list[DatasetRow]:
    return _SqlDatasets(connection).rows(dataset_id)


def create_dataset(connection: Connection, **fields) -> Dataset:
    return _datasets.create(_SqlDatasets(connection), **fields)


def update_dataset(connection: Connection, dataset_id: str, **fields) -> Dataset:
    return _datasets.update(_SqlDatasets(connection), dataset_id, **fields)


def put_dataset(connection: Connection, dataset: Dataset, rows: list[DatasetRow]) -> Dataset:
    return _datasets.put(_SqlDatasets(connection), dataset, rows)


def get_dataset(connection: Connection, dataset_id: str) -> Dataset | None:
    return _SqlDatasets(connection).get(dataset_id)


def delete_dataset(connection: Connection, dataset_id: str, *, project_id: str) -> Dataset:
    return _datasets.delete(_SqlDatasets(connection), dataset_id, project_id=project_id)


def delete_datasets_for_project(connection: Connection, project_id: str) -> int:
    return _SqlDatasets(connection).delete_for_project(project_id)


def random_dataset_row(connection: Connection, dataset: Dataset | None) -> DatasetRow | None:
    """One of its rows; None without a dataset."""
    return _datasets.random_row(_SqlDatasets(connection), dataset)


# --------------------------------------------------------------------------- an entry of the history, to read (CR-1)
from .application import record_view as _record_view  # noqa: E402

__all__ += ['execution_view', 'run_view', 'HISTORY_RUN_TYPES']

execution_view = _record_view.of_execution
run_view = _record_view.of_run
HISTORY_RUN_TYPES = tuple(_record_view.KINDS_OF_RUN)   # the runs that are an entry of the history themselves

from .application import evidence_report as _evidence_report  # noqa: E402

__all__ += ['EVIDENCE_FORMAT', 'evidence_report', 'evidence_report_of_many']
EVIDENCE_FORMAT = _evidence_report.FORMAT
evidence_report = _evidence_report.build
evidence_report_of_many = _evidence_report.build_many

from .application import verdict as _verdict  # noqa: E402

__all__ += ['verdict_messages', 'read_verdict', 'UnusableVerdict']
verdict_messages = _verdict.messages
read_verdict = _verdict.read_answer
UnusableVerdict = _verdict.UnusableAnswer

from .application import failure_report as _failure_report  # noqa: E402
from .application.failure_report import FailurePorts  # noqa: E402

__all__ += ['FAILURE_FORMAT', 'FailurePorts', 'failure_report', 'failure_brief', 'answer_brief']
FAILURE_FORMAT = _failure_report.FORMAT
failure_report = _failure_report.build
failure_brief = _failure_report.brief_markdown
answer_brief = _failure_report.answer_brief

from .infrastructure import data_folder as _data_folder  # noqa: E402

__all__ += ['configure_data_folder', 'scheduler_running']
configure_data_folder = _data_folder.configure


def scheduler_running() -> bool:
    """Whether a live scheduler holds this installation's lock (the scheduled runs only happen while it does)."""
    return scheduler_active(_data_folder.folder())


def write_evidence_view(record_id: str, html: str) -> str:
    """Keeps the HTML evidence of an entry in this installation's evidence folder, to be opened at
    /evidence/<record_id>/<file>; returns the file's name."""
    folder = _data_folder.folder() / 'evidence'
    folder.mkdir(parents=True, exist_ok=True)
    name = f'{record_id}-view.html'
    (folder / name).write_text(html, encoding='utf-8')
    return name


__all__ += ['write_evidence_view']


# --------------------------------------------------------------------------- sending from the workbench (CR-3)
from .application import execution_payload as _execution_payload  # noqa: E402
from .application import http_engine as _http_engine  # noqa: E402
from .application import requests as _requests  # noqa: E402
from .application import token_refresh as _token_refresh  # noqa: E402
from .application.requests import DynamicPorts, TRANSIENT_ID  # noqa: E402
from .application.token_refresh import Refreshed, TokenPorts  # noqa: E402
from .infrastructure import token_sources as _token_sources  # noqa: E402

__all__ += ['DynamicPorts', 'TRANSIENT_ID', 'resolve_target', 'technical_of', 'request_key', 'result_of', 'placeholders',
            'BUILTIN_VARIABLES', 'builtin_values', 'resolve_dynamic', 'random_names', 'dynamic_values', 'execution_payload', 'evidence_size', 'Refreshed', 'TokenPorts',
            'token_needs_refresh', 'refresh_token', 'token_request', 'token_command']
resolve_target = _requests.resolve_target
technical_of = _requests.technical_of
request_key = _requests.request_key
result_of = _requests.result_of
placeholders = _requests.placeholders
BUILTIN_VARIABLES = _requests.BUILTIN_VARIABLES
builtin_values = _requests.builtin_values
dynamic_values = _http_engine.dynamic_values
resolve_dynamic = _requests.resolve_dynamic
random_names = _requests.random_names
token_needs_refresh = _token_refresh.needs_refresh
refresh_token = _token_refresh.refresh
token_request = _token_sources.request
token_command = _token_sources.run_command


def evidence_size(name: str) -> int | None:
    """The size of a file of this installation's evidence folder, or None when it is not there."""
    path = _data_folder.folder() / 'evidence' / name
    return path.stat().st_size if path.is_file() else None


def execution_payload(item: dict, **versions) -> dict:
    """One run as the engines answer it, as `execution.executions.record` takes it (application/execution_payload)."""
    return _execution_payload.build(item, evidence_size, **versions)

from .infrastructure import event_log as _event_log  # noqa: E402

__all__ += ['log_event', 'recent_log', 'data_folder']
log_event = _event_log.event
recent_log = _event_log.recent
data_folder = _data_folder.folder


# --------------------------------------------------------------------------- running a browser test (CR-3)
from .infrastructure import recorder as _recorder  # noqa: E402
from .infrastructure.mcp_driver import McpDriver  # noqa: E402

__all__ += ['McpDriver', 'evidence_dir', 'ui_driver', 'ui_session', 'ui_session_secret_name']


def ui_session_secret_name(environment_id: str) -> str:
    """The secret that keeps the UI session someone captured by hand for an environment (cookies, storage)."""
    return f'LTW_UI_SESSION_{environment_id}'


def evidence_dir():
    folder = _data_folder.folder() / 'evidence'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def ui_session(read_secret, environment_id: str) -> dict | None:
    """The UI session someone captured by hand for that environment (cookies and storage), or None."""
    import json
    raw = read_secret(ui_session_secret_name(environment_id))
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def ui_driver(mode: str | None, session_state) -> UiDriver:
    """The browser a UI test runs in, by the environment's session mode: Playwright with its saved session (None),
    the live browser left signed in ('live') or the person's own Chrome through the MCP bridge ('mcp')."""
    if mode == 'mcp':
        return McpDriver(evidence_dir)
    return PlaywrightDriver(evidence_dir, session_state, live=mode == 'live', live_port=DEFAULT_LIVE_PORT)


# --------------------------------------------------------------------------- the browser on the desktop (CR-3)
__all__ += ['open_browser', 'record_script']


def open_browser(url: str) -> None:
    """A visible browser window that only looks (nothing recorded or saved); blocks until it is closed."""
    _recorder.open_browser(url)


def record_script(url: str) -> str:
    """What the person does in a visible browser window, as the Playwright Codegen script (Python) it wrote; blocks
    until the window is closed. The script is text to be parsed, never executed."""
    return _recorder.launch_codegen(url)


# --------------------------------------------------------------------------- what is configured of an environment (CR-7)
from .domain.environment_configuration import (  # noqa: E402
    DEFAULT_BRIDGE_PORT, DEFAULT_LIVE_PORT, SESSION_SAVED_AT, EnvironmentConfiguration, TokenSource, check_base_url,
    configuration, configured, token_source)
from feid_quality.platform.mcp import bridge as _bridge  # noqa: E402

__all__ += ['DEFAULT_BRIDGE_PORT', 'DEFAULT_LIVE_PORT', 'SESSION_SAVED_AT', 'EnvironmentConfiguration', 'TokenSource',
            'check_base_url', 'configuration', 'configured', 'token_source', 'capture_session', 'live_browser_running',
            'open_live_browser', 'close_live_browser', 'forget_live_profile', 'bridge_running', 'open_bridge',
            'close_bridge']


def capture_session(url: str) -> dict:
    """The session (cookies, storage) of who signs in by hand in a visible window; blocks until it is closed."""
    return _recorder.capture_session(url)


def live_browser_running(port: int) -> bool:
    return _recorder.live_browser_running(port)


def open_live_browser(environment_id: str, url: str, port: int) -> None:
    """Opens the environment's own Chromium (its profile stays on disk) and leaves it open, to be driven live."""
    _recorder.launch_live_browser(environment_id, url, port)


def close_live_browser(port: int) -> None:
    _recorder.close_live_browser(port)


def forget_live_profile(environment_id: str) -> None:
    """The live browser's profile of that environment, if any. One still open stays to be cleaned later."""
    _recorder.delete_live_profile(environment_id)


def bridge_running(port: int) -> bool:
    return _bridge.mcp_server_running(port)


def open_bridge(port: int, profile: str | None) -> None:
    """The Playwright MCP bridge to the person's own Chrome, through its extension."""
    _bridge.launch_mcp_bridge(port, profile)


def close_bridge(port: int) -> None:
    _bridge.close_mcp_bridge(port)


from .domain.urls import normalize_url, split_url, validate_base_url  # noqa: E402
from .domain.environment import environment_flags, environment_kind_label  # noqa: E402

__all__ += ['normalize_url', 'split_url', 'validate_base_url', 'environment_flags', 'environment_kind_label']


# --------------------------------------------------------------------------- the response tools of the workbench (CR-3)
from .infrastructure.connectivity import check_connectivity  # noqa: E402

__all__ += ['curl_command', 'describe_rule', 'body_differences', 'check_connectivity']
curl_command = _failure_report.curl_command
describe_rule = _failure_report.describe_rule
body_differences = _requests.body_differences


# --------------------------------------------------------------------------- a conversation turn (CR-3)
from .application import conversation as _conversation  # noqa: E402

__all__ += ['conversation_body', 'conversation_answer', 'option_labels', 'saved_turn_body', 'saved_turn_checks',
            'thread_from']
conversation_body = _conversation.turn_body
saved_turn_body = _conversation.saved_turn_body
saved_turn_checks = _conversation.saved_turn_checks
thread_from = _conversation.thread_from
conversation_answer = _conversation.read_answer
option_labels = _conversation.option_labels


# --------------------------------------------------------------------------- what the AI model is asked (CR-3)
from .application import conversation_ai as _conversation_ai  # noqa: E402
from .application import failure_explanation as _failure_explanation  # noqa: E402

__all__ += ['explanation_messages', 'conversation_verdict_messages', 'read_conversation_verdict', 'turn_messages',
            'read_turn', 'assistant_messages', 'read_assistant']
explanation_messages = _failure_explanation.messages
conversation_verdict_messages = _conversation_ai.verdict_messages
read_conversation_verdict = _conversation_ai.read_verdict
turn_messages = _conversation_ai.turn_messages
read_turn = _conversation_ai.read_turn
assistant_messages = _conversation_ai.assistant_messages
read_assistant = _conversation_ai.read_assistant


# --------------------------------------------------------------------------- the views of a frontend, with a browser (CR-6)
from .application import views as _views  # noqa: E402
from .domain.views import Crawl, view_url  # noqa: E402
from .infrastructure.view_browser import open_pages  # noqa: E402

__all__ += ['check_view', 'crawl_views', 'Crawl', 'view_url']


def check_view(url: str) -> dict:
    """Loads one view with a headless browser: {ok, status, looks_missing, title, detail}."""
    return _views.check_view(url, open_pages)


def crawl_views(walk: Crawl, base_url: str, max_pages: int, batch: int) -> Crawl:
    """Walks up to `batch` more pages of the site's rendered links, inside its origin."""
    return _views.crawl(walk, base_url, max_pages, batch, open_pages)


def failure_category(fields: dict) -> str:
    """What kind of problem a failed run of a request points to (auth, not_found, contract_mismatch, network…), from
    the fields its engine answered — the same heuristic as the failure brief."""
    view = {'status': fields.get('status'), 'error': fields.get('error'), 'network_error': bool(fields.get('network_error')),
            'assertions': fields.get('assertions') or [], 'http_status': fields.get('http_status'),
            'response': fields.get('response')}
    return _failure_report.diagnose(view, _failure_report.kind_of(view))['category']


__all__ += ['failure_category']
