"""SQL implementation of `ImplementationRepository`, bound to the connection of the current unit of work. An
implementation is stored with its steps as one aggregate: saving rewrites its step rows."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.implementation import ImplementationStep, StepKind, TestImplementation
from .tables import IMPLEMENTATION_STEPS, TEST_IMPLEMENTATIONS

I, S = TEST_IMPLEMENTATIONS.c, IMPLEMENTATION_STEPS.c


class SqlImplementationRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, implementation_id: str) -> TestImplementation | None:
        found = self._select(I.id == implementation_id)
        return found[0] if found else None

    def for_specification(self, specification_id: str) -> list[TestImplementation]:
        return self._select(I.specification_id == specification_id)

    def list(self, project_id: str) -> list[TestImplementation]:
        return self._select(I.project_id == project_id)

    def add(self, implementation: TestImplementation) -> None:
        self._connection.execute(insert(TEST_IMPLEMENTATIONS).values(**_row(implementation)))
        self._write_steps(implementation)

    def update(self, implementation: TestImplementation) -> None:
        self._connection.execute(update(TEST_IMPLEMENTATIONS).where(I.id == implementation.id)
                                 .values(**_row(implementation)))
        self._connection.execute(delete(IMPLEMENTATION_STEPS).where(S.implementation_id == implementation.id))
        self._write_steps(implementation)

    def delete(self, implementation_id: str) -> None:
        self._connection.execute(delete(IMPLEMENTATION_STEPS).where(S.implementation_id == implementation_id))
        self._connection.execute(delete(TEST_IMPLEMENTATIONS).where(I.id == implementation_id))

    def _write_steps(self, implementation: TestImplementation) -> None:
        if implementation.steps:
            self._connection.execute(insert(IMPLEMENTATION_STEPS), [
                {'id': s.id, 'implementation_id': implementation.id, 'position': s.position,
                 'test_step_id': s.test_step_id, 'kind': s.kind.value, 'technical': s.technical}
                for s in implementation.steps])

    def _select(self, condition) -> list[TestImplementation]:
        rows = self._connection.execute(select(TEST_IMPLEMENTATIONS).where(condition)
                                        .order_by(I.created_at, I.id)).mappings().all()
        if not rows:
            return []
        ids = [r['id'] for r in rows]
        steps = defaultdict(list)
        for start in range(0, len(ids), 500):   # stay below the bound-parameter limits of every dialect
            query = select(IMPLEMENTATION_STEPS).where(S.implementation_id.in_(ids[start:start + 500])) \
                .order_by(S.implementation_id, S.position)
            for s in self._connection.execute(query).mappings():
                steps[s['implementation_id']].append(ImplementationStep(
                    id=s['id'], position=s['position'], test_step_id=s['test_step_id'], kind=StepKind(s['kind']),
                    technical=s['technical'] or {}))
        return [_implementation(r, tuple(steps[r['id']])) for r in rows]


def _row(i: TestImplementation) -> dict:
    return {'id': i.id, 'project_id': i.project_id, 'title': i.title, 'specification_id': i.specification_id,
            'specification_version': i.specification_version, 'version': i.version,
            'environment_id': i.environment_id, 'tags': list(i.tags), 'settings': i.settings,
            'attributes': i.attributes, 'created_by': i.created_by, 'created_at': i.created_at,
            'updated_by': i.updated_by, 'updated_at': i.updated_at}


def _implementation(row, steps) -> TestImplementation:
    return TestImplementation(
        id=row['id'], project_id=row['project_id'], title=row['title'] or '',
        specification_id=row['specification_id'], specification_version=row['specification_version'],
        version=row['version'], environment_id=row['environment_id'], tags=tuple(row['tags'] or ()),
        settings=row['settings'] or {}, attributes=row['attributes'] or {}, steps=steps, created_by=row['created_by'],
        created_at=row['created_at'], updated_by=row['updated_by'], updated_at=row['updated_at'])
