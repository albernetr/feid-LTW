"""SQL implementation of `HistoryRepository`, bound to the connection of the current unit of work: only the columns the
history lists, never the steps, evaluations or evidence of an execution."""
from __future__ import annotations

from sqlalchemy import Connection, delete, select

from ...application.history import Entry, RunHeader
from ...application.record_view import KINDS_OF_RUN
from ...domain.execution import ExecutionStatus, Outcome
from .tables import EVALUATIONS, EVIDENCE, STEP_EXECUTIONS, TEST_EXECUTIONS, TEST_RUNS

R, X = TEST_RUNS.c, TEST_EXECUTIONS.c
_CHUNK = 500   # stay below the bound-parameter limits of every dialect


def _chunks(values: list[str]):
    for start in range(0, len(values), _CHUNK):
        yield values[start:start + _CHUNK]


class SqlHistoryRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def entries(self, project_id: str | None) -> list[Entry]:
        executions = select(X.id, X.project_id, X.outcome, X.started_at, X.executed_by, X.metrics, X.error_message,
                            X.attributes)
        runs = select(R.id, R.project_id, R.target_type, R.outcome, R.started_at, R.requested_by, R.duration_ms,
                      R.summary, R.attributes).where(R.target_type.in_(KINDS_OF_RUN),
                                                     R.execution_status == ExecutionStatus.FINISHED.value)
        if project_id is not None:
            executions, runs = executions.where(X.project_id == project_id), runs.where(R.project_id == project_id)
        return [_execution(r) for r in self._connection.execute(executions).mappings()] + \
            [_run(r) for r in self._connection.execute(runs).mappings()]

    def run_headers(self, project_id: str | None) -> list[RunHeader]:
        query = select(R.id, R.project_id, R.parent_run_id, R.started_at, R.execution_status)
        if project_id is not None:
            query = query.where(R.project_id == project_id)
        return [RunHeader(id=r['id'], project_id=r['project_id'], parent_run_id=r['parent_run_id'],
                          started_at=r['started_at'], execution_status=ExecutionStatus(r['execution_status']))
                for r in self._connection.execute(query).mappings()]

    def runs_of(self, execution_ids: set[str]) -> set[str]:
        return {r[0] for chunk in _chunks(sorted(execution_ids))
                for r in self._connection.execute(select(X.test_run_id).where(X.id.in_(chunk)))}

    def executions_of(self, run_ids: list[str]) -> list[str]:
        return [r[0] for chunk in _chunks(run_ids)
                for r in self._connection.execute(select(X.id).where(X.test_run_id.in_(chunk)))]

    def evidence_of(self, execution_ids: list[str]) -> list[str]:
        return [r[0] for chunk in _chunks(execution_ids) for r in self._connection.execute(
            select(EVIDENCE.c.storage_path).where(EVIDENCE.c.test_execution_id.in_(chunk)))]

    def delete_runs(self, run_ids: list[str], execution_ids: list[str]) -> None:
        """(ON DELETE CASCADE is not relied on: SQLite may not enforce it.)"""
        for chunk in _chunks(execution_ids):
            for table in (STEP_EXECUTIONS, EVALUATIONS, EVIDENCE):
                self._connection.execute(delete(table).where(table.c.test_execution_id.in_(chunk)))
            self._connection.execute(delete(TEST_EXECUTIONS).where(X.id.in_(chunk)))
        for chunk in _chunks(run_ids):   # what is inside a run goes before it
            self._connection.execute(delete(TEST_RUNS).where(R.id.in_(chunk), R.parent_run_id.is_not(None)))
        for chunk in _chunks(run_ids):
            self._connection.execute(delete(TEST_RUNS).where(R.id.in_(chunk)))


def _execution(row) -> Entry:
    attributes, metrics = row['attributes'] or {}, row['metrics'] or {}
    return Entry(id=row['id'], project_id=row['project_id'], kind=attributes.get('type') or 'api',
                 name=attributes.get('case_name') or '', outcome=_outcome(row['outcome']), started_at=row['started_at'],
                 executed_by=row['executed_by'], http_status=metrics.get('http_status'),
                 duration_ms=metrics.get('duration_ms'), error=row['error_message'] or '',
                 workflow=attributes.get('suite_name') or '')


def _run(row) -> Entry:
    attributes, summary = row['attributes'] or {}, row['summary'] or {}
    kind = KINDS_OF_RUN[row['target_type']]
    parts = summary.get('case_runs') if kind == 'suite' else summary.get('item_runs')
    return Entry(id=row['id'], project_id=row['project_id'], kind=kind,
                 name=attributes.get('suite_name') or attributes.get('group_name') or '',
                 outcome=_outcome(row['outcome']), started_at=row['started_at'], executed_by=row['requested_by'],
                 duration_ms=row['duration_ms'], error=attributes.get('error') or '', parts=len(parts or []))


def _outcome(value) -> Outcome | None:
    return Outcome(value) if value else None
