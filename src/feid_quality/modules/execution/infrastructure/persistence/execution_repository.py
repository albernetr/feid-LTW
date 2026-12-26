"""SQL repository of runs and executions, bound to the connection of the current unit of work. An execution is
stored with its steps, evaluations and evidence as one aggregate: saving it rewrites those rows."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import Connection, and_, delete, insert, select, true, update

from ...domain.execution import (
    EvaluationKind, Evaluation, Evidence, EvidenceKind, ExecutionStatus, Outcome, RunTrigger, StepExecution,
    TargetType, TestExecution, TestRun)
from .tables import EVALUATIONS, EVIDENCE, STEP_EXECUTIONS, TEST_EXECUTIONS, TEST_RUNS

R, X = TEST_RUNS.c, TEST_EXECUTIONS.c
_CHUNK = 500   # stay below the bound-parameter limits of every dialect


def _outcome(value):
    return Outcome(value) if value else None


class SqlExecutionRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    # ------------------------------------------------------------------ runs

    def get_run(self, run_id: str) -> TestRun | None:
        row = self._connection.execute(select(TEST_RUNS).where(R.id == run_id)).mappings().first()
        return _run(row) if row else None

    def list_runs(self, project_id: str | None = None) -> list[TestRun]:
        query = select(TEST_RUNS).order_by(R.started_at.desc(), R.id)
        if project_id is not None:
            query = query.where(R.project_id == project_id)
        return [_run(r) for r in self._connection.execute(query).mappings()]

    def save_run(self, run: TestRun) -> None:
        values = _run_row(run)
        if self._connection.execute(select(R.id).where(R.id == run.id)).first():
            self._connection.execute(update(TEST_RUNS).where(R.id == run.id).values(**values))
        else:
            self._connection.execute(insert(TEST_RUNS).values(**values))

    def delete_run(self, run_id: str) -> None:
        """With its executions and the runs inside it (ON DELETE CASCADE is not relied on: SQLite may not
        enforce it)."""
        children = [r[0] for r in self._connection.execute(select(R.id).where(R.parent_run_id == run_id))]
        for child in children:
            self.delete_run(child)
        for execution_id in [r[0] for r in self._connection.execute(select(X.id).where(X.test_run_id == run_id))]:
            self.delete_execution(execution_id)
        self._connection.execute(delete(TEST_RUNS).where(R.id == run_id))

    # ------------------------------------------------------------------ executions

    def get_execution(self, execution_id: str) -> TestExecution | None:
        found = self._executions(X.id == execution_id)
        return found[0] if found else None

    def list_executions(self, project_id: str | None = None, run_id: str | None = None) -> list[TestExecution]:
        conditions = [true()]
        if project_id is not None:
            conditions.append(X.project_id == project_id)
        if run_id is not None:
            conditions.append(X.test_run_id == run_id)
        return self._executions(and_(*conditions))

    def save_execution(self, execution: TestExecution) -> None:
        values = _execution_row(execution)
        if self._connection.execute(select(X.id).where(X.id == execution.id)).first():
            self._connection.execute(update(TEST_EXECUTIONS).where(X.id == execution.id).values(**values))
            self._delete_children(execution.id)
        else:
            self._connection.execute(insert(TEST_EXECUTIONS).values(**values))
        self._write_children(execution)

    def delete_execution(self, execution_id: str) -> None:
        self._delete_children(execution_id)
        self._connection.execute(delete(TEST_EXECUTIONS).where(X.id == execution_id))

    def delete_for_project(self, project_id: str) -> int:
        runs = [r[0] for r in self._connection.execute(
            select(R.id).where((R.project_id == project_id) & R.parent_run_id.is_(None)))]
        for run_id in runs:
            self.delete_run(run_id)
        for execution_id in [r[0] for r in self._connection.execute(select(X.id).where(X.project_id == project_id))]:
            self.delete_execution(execution_id)
        self._connection.execute(delete(TEST_RUNS).where(R.project_id == project_id))
        return len(runs)

    def _delete_children(self, execution_id: str) -> None:
        for table in (STEP_EXECUTIONS, EVALUATIONS, EVIDENCE):
            self._connection.execute(delete(table).where(table.c.test_execution_id == execution_id))

    def _write_children(self, e: TestExecution) -> None:
        if e.steps:
            self._connection.execute(insert(STEP_EXECUTIONS), [
                {'id': s.id, 'test_execution_id': e.id, 'implementation_step_id': s.implementation_step_id,
                 'position': s.position, 'outcome': s.outcome.value if s.outcome else None, 'request': s.request,
                 'response': s.response, 'extracted': s.extracted, 'duration_ms': s.duration_ms,
                 'attributes': s.attributes} for s in e.steps])
        if e.evaluations:
            self._connection.execute(insert(EVALUATIONS), [
                {'id': v.id, 'test_execution_id': e.id, 'step_position': v.step_position, 'position': v.position,
                 'kind': v.kind.value, 'rule': v.rule, 'passed': v.passed, 'actual': v.actual, 'message': v.message,
                 'evaluator': v.evaluator} for v in e.evaluations])
        if e.evidence:
            self._connection.execute(insert(EVIDENCE), [
                {'id': v.id, 'test_execution_id': e.id, 'step_position': v.step_position, 'kind': v.kind.value,
                 'media_type': v.media_type, 'storage_path': v.storage_path, 'size_bytes': v.size_bytes,
                 'sha256': v.sha256, 'created_at': v.created_at} for v in e.evidence])

    def _executions(self, condition) -> list[TestExecution]:
        rows = self._connection.execute(select(TEST_EXECUTIONS).where(condition)
                                        .order_by(X.started_at.desc(), X.id)).mappings().all()
        if not rows:
            return []
        ids = [r['id'] for r in rows]
        steps, evaluations, evidence = defaultdict(list), defaultdict(list), defaultdict(list)
        for start in range(0, len(ids), _CHUNK):
            chunk = ids[start:start + _CHUNK]
            for s in self._connection.execute(select(STEP_EXECUTIONS).where(
                    STEP_EXECUTIONS.c.test_execution_id.in_(chunk)).order_by(STEP_EXECUTIONS.c.position)).mappings():
                steps[s['test_execution_id']].append(StepExecution(
                    id=s['id'], position=s['position'], outcome=_outcome(s['outcome']),
                    implementation_step_id=s['implementation_step_id'], request=s['request'], response=s['response'],
                    extracted=s['extracted'] or {}, duration_ms=s['duration_ms'], attributes=s['attributes'] or {}))
            for v in self._connection.execute(select(EVALUATIONS).where(
                    EVALUATIONS.c.test_execution_id.in_(chunk)).order_by(EVALUATIONS.c.position)).mappings():
                evaluations[v['test_execution_id']].append(Evaluation(
                    id=v['id'], position=v['position'], rule=v['rule'], passed=bool(v['passed']), actual=v['actual'],
                    kind=EvaluationKind(v['kind']), step_position=v['step_position'], message=v['message'] or '',
                    evaluator=v['evaluator']))
            for v in self._connection.execute(select(EVIDENCE).where(
                    EVIDENCE.c.test_execution_id.in_(chunk)).order_by(EVIDENCE.c.id)).mappings():
                evidence[v['test_execution_id']].append(Evidence(
                    id=v['id'], kind=EvidenceKind(v['kind']), storage_path=v['storage_path'],
                    media_type=v['media_type'], step_position=v['step_position'], size_bytes=v['size_bytes'],
                    sha256=v['sha256'], created_at=v['created_at']))
        return [_execution(r, tuple(steps[r['id']]), tuple(evaluations[r['id']]), tuple(evidence[r['id']]))
                for r in rows]


def _run_row(r: TestRun) -> dict:
    return {'id': r.id, 'project_id': r.project_id, 'parent_run_id': r.parent_run_id, 'trigger': r.trigger.value,
            'requested_by': r.requested_by, 'target_type': r.target_type.value, 'target_id': r.target_id,
            'environment_id': r.environment_id, 'execution_status': r.execution_status.value,
            'outcome': r.outcome.value if r.outcome else None, 'summary': r.summary, 'attributes': r.attributes,
            'correlation_id': r.correlation_id, 'started_at': r.started_at, 'finished_at': r.finished_at,
            'duration_ms': r.duration_ms}


def _run(row) -> TestRun:
    return TestRun(
        id=row['id'], project_id=row['project_id'], parent_run_id=row['parent_run_id'],
        trigger=RunTrigger(row['trigger']), requested_by=row['requested_by'], target_type=TargetType(row['target_type']),
        target_id=row['target_id'], environment_id=row['environment_id'],
        execution_status=ExecutionStatus(row['execution_status']), outcome=_outcome(row['outcome']),
        summary=row['summary'] or {}, attributes=row['attributes'] or {}, correlation_id=row['correlation_id'],
        started_at=row['started_at'], finished_at=row['finished_at'], duration_ms=row['duration_ms'])


def _execution_row(e: TestExecution) -> dict:
    return {'id': e.id, 'test_run_id': e.run_id, 'project_id': e.project_id, 'implementation_id': e.implementation_id,
            'implementation_version': e.implementation_version, 'specification_id': e.specification_id,
            'specification_version': e.specification_version, 'environment_id': e.environment_id,
            'executed_by': e.executed_by, 'position': e.position, 'execution_status': e.execution_status.value,
            'outcome': e.outcome.value if e.outcome else None, 'effective_configuration': e.effective_configuration,
            'error_message': e.error_message, 'metrics': e.metrics, 'attributes': e.attributes,
            'started_at': e.started_at, 'finished_at': e.finished_at, 'duration_ms': e.duration_ms}


def _execution(row, steps, evaluations, evidence) -> TestExecution:
    return TestExecution(
        id=row['id'], run_id=row['test_run_id'], project_id=row['project_id'],
        implementation_id=row['implementation_id'], implementation_version=row['implementation_version'],
        specification_id=row['specification_id'], specification_version=row['specification_version'],
        environment_id=row['environment_id'], executed_by=row['executed_by'], position=row['position'],
        execution_status=ExecutionStatus(row['execution_status']), outcome=_outcome(row['outcome']),
        effective_configuration=row['effective_configuration'] or {}, error_message=row['error_message'] or '',
        metrics=row['metrics'] or {}, attributes=row['attributes'] or {}, started_at=row['started_at'],
        finished_at=row['finished_at'], duration_ms=row['duration_ms'], steps=steps, evaluations=evaluations,
        evidence=evidence)
