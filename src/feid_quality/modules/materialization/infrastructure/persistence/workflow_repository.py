"""SQL repository of workflows: a workflow is stored with its steps as one aggregate."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.workflow import DatasetDraw, FailurePolicy, TestWorkflow, WorkflowStep
from .tables import TEST_WORKFLOWS, WORKFLOW_STEPS

W, S = TEST_WORKFLOWS.c, WORKFLOW_STEPS.c


class SqlWorkflowRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, workflow_id: str) -> TestWorkflow | None:
        found = self._select(W.id == workflow_id)
        return found[0] if found else None

    def list(self, project_id: str) -> list[TestWorkflow]:
        return self._select(W.project_id == project_id)

    def for_specification(self, specification_id: str) -> list[TestWorkflow]:
        return self._select(W.specification_id == specification_id)

    def add(self, workflow: TestWorkflow) -> None:
        self._connection.execute(insert(TEST_WORKFLOWS).values(**_row(workflow)))
        self._write_steps(workflow)

    def update(self, workflow: TestWorkflow) -> None:
        self._connection.execute(update(TEST_WORKFLOWS).where(W.id == workflow.id).values(**_row(workflow)))
        self._connection.execute(delete(WORKFLOW_STEPS).where(S.workflow_id == workflow.id))
        self._write_steps(workflow)

    def delete(self, workflow_id: str) -> None:
        self._connection.execute(delete(WORKFLOW_STEPS).where(S.workflow_id == workflow_id))
        self._connection.execute(delete(TEST_WORKFLOWS).where(W.id == workflow_id))

    def _write_steps(self, workflow: TestWorkflow) -> None:
        if workflow.steps:
            self._connection.execute(insert(WORKFLOW_STEPS), [
                {'id': s.id, 'workflow_id': workflow.id, 'position': s.position, 'alias': s.alias,
                 'implementation_id': s.implementation_id, 'environment_id': s.environment_id,
                 'enrich': [dict(op) for op in s.enrich]} for s in workflow.steps])

    def _select(self, condition) -> list[TestWorkflow]:
        rows = self._connection.execute(select(TEST_WORKFLOWS).where(condition)
                                        .order_by(W.created_at.desc(), W.id)).mappings().all()
        if not rows:
            return []
        ids = [r['id'] for r in rows]
        steps = defaultdict(list)
        for start in range(0, len(ids), 500):
            query = select(WORKFLOW_STEPS).where(S.workflow_id.in_(ids[start:start + 500])).order_by(S.position)
            for s in self._connection.execute(query).mappings():
                steps[s['workflow_id']].append(WorkflowStep(
                    id=s['id'], position=s['position'], alias=s['alias'], implementation_id=s['implementation_id'],
                    environment_id=s['environment_id'], enrich=tuple(s['enrich'] or ())))
        return [_workflow(r, tuple(steps[r['id']])) for r in rows]


def _row(w: TestWorkflow) -> dict:
    return {'id': w.id, 'project_id': w.project_id, 'title': w.title, 'version': w.version,
            'environment_id': w.environment_id, 'specification_id': w.specification_id,
            'specification_version': w.specification_version, 'on_failure': w.on_failure.value,
            'retries': w.retries, 'retry_delay_s': w.retry_delay_s, 'variables': w.variables, 'seq_start': w.seq_start,
            'draws': [{'alias': d.alias, 'dataset_id': d.dataset_id} for d in w.draws], 'attributes': w.attributes,
            'created_by': w.created_by, 'created_at': w.created_at, 'updated_by': w.updated_by,
            'updated_at': w.updated_at}


def _workflow(row, steps) -> TestWorkflow:
    return TestWorkflow(
        id=row['id'], project_id=row['project_id'], title=row['title'], version=row['version'],
        environment_id=row['environment_id'], specification_id=row['specification_id'],
        specification_version=row['specification_version'], on_failure=FailurePolicy(row['on_failure']),
        retries=row['retries'], retry_delay_s=row['retry_delay_s'], variables=row['variables'] or {},
        seq_start=row['seq_start'], draws=tuple(DatasetDraw(d['alias'], d['dataset_id']) for d in row['draws'] or ()),
        attributes=row['attributes'] or {}, steps=steps, created_by=row['created_by'], created_at=row['created_at'],
        updated_by=row['updated_by'], updated_at=row['updated_at'])
