"""Public facade of `execution`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

from sqlalchemy import Connection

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
    'delete_run', 'delete_execution', 'delete_for_project',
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


def delete_run(connection: Connection, run_id: str) -> TestRun:
    return _records.delete_run(SqlExecutionRepository(connection), run_id)


def delete_execution(connection: Connection, execution_id: str) -> TestExecution:
    return _records.delete_execution(SqlExecutionRepository(connection), execution_id)


def delete_for_project(connection: Connection, project_id: str) -> int:
    return SqlExecutionRepository(connection).delete_for_project(project_id)
