"""SQL implementation of `SpecificationRepository`, bound to the connection of the current unit of work. A
specification is stored with its steps as one aggregate: saving rewrites its step rows."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import Connection, delete, func, insert, select, update

from feid_quality.shared_kernel.artifacts import LifecycleStatus, Priority

from ...domain.specification import Source, TestSpecification, TestStep, TestType
from .tables import TEST_SPECIFICATIONS, TEST_STEPS

S, T = TEST_SPECIFICATIONS.c, TEST_STEPS.c


class SqlSpecificationRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, specification_id: str) -> TestSpecification | None:
        rows = self._connection.execute(select(TEST_SPECIFICATIONS).where(S.id == specification_id)).mappings().all()
        found = self._assemble(rows)
        return found[0] if found else None

    def list(self, project_id: str) -> list[TestSpecification]:
        """Newest first, the order the v1 always showed."""
        rows = self._connection.execute(select(TEST_SPECIFICATIONS).where(S.project_id == project_id)
                                        .order_by(S.created_at.desc(), S.id)).mappings().all()
        return self._assemble(rows)

    def code_owner(self, project_id: str, code: str) -> str | None:
        return self._connection.execute(select(S.id).where(S.project_id == project_id, S.code == code)).scalar()

    def count_with_schema(self, schema_ref: str, schema_version: int) -> int:
        return self._connection.execute(select(func.count()).where(
            S.schema_ref == schema_ref, S.schema_version == schema_version)).scalar() or 0

    def steps_in_use(self, step_ids: list[str]) -> set[str]:
        if not step_ids:
            return set()
        return set(self._connection.execute(select(T.id).where(T.id.in_(step_ids))).scalars())

    def add(self, specification: TestSpecification) -> None:
        self._connection.execute(insert(TEST_SPECIFICATIONS).values(**_row(specification)))
        self._write_steps(specification)

    def update(self, specification: TestSpecification) -> None:
        self._connection.execute(update(TEST_SPECIFICATIONS).where(S.id == specification.id)
                                 .values(**_row(specification)))
        self._connection.execute(delete(TEST_STEPS).where(T.specification_id == specification.id))
        self._write_steps(specification)

    def delete(self, specification_id: str) -> None:
        self._connection.execute(delete(TEST_STEPS).where(T.specification_id == specification_id))
        self._connection.execute(delete(TEST_SPECIFICATIONS).where(S.id == specification_id))

    def _write_steps(self, specification: TestSpecification) -> None:
        if specification.steps:
            self._connection.execute(insert(TEST_STEPS), [
                {'id': s.id, 'specification_id': specification.id, 'position': s.position, 'action': s.action,
                 'expected': s.expected, 'data': s.data, 'mapping': s.mapping} for s in specification.steps])

    def _assemble(self, rows) -> list[TestSpecification]:
        if not rows:
            return []
        ids = [r['id'] for r in rows]
        steps = defaultdict(list)
        for start in range(0, len(ids), 500):   # stay below the bound-parameter limits of every dialect
            query = select(TEST_STEPS).where(T.specification_id.in_(ids[start:start + 500])) \
                .order_by(T.specification_id, T.position)
            for s in self._connection.execute(query).mappings():
                steps[s['specification_id']].append(TestStep(
                    id=s['id'], position=s['position'], action=s['action'], expected=s['expected'],
                    data=s['data'] or {}, mapping=s['mapping'] or {}))
        return [_specification(r, tuple(steps[r['id']])) for r in rows]


def _row(s: TestSpecification) -> dict:
    return {'id': s.id, 'project_id': s.project_id, 'code': s.code, 'title': s.title,
            'preconditions': s.preconditions, 'lifecycle_status': s.lifecycle_status.value, 'version': s.version,
            'priority': s.priority.value, 'test_type': s.test_type.value, 'feature_id': s.feature_id,
            'schema_ref': s.schema_ref, 'schema_version': s.schema_version, 'attributes': s.attributes,
            'tags': list(s.tags), 'source': s.source.value, 'created_by': s.created_by, 'created_at': s.created_at,
            'updated_by': s.updated_by, 'updated_at': s.updated_at}


def _specification(row, steps) -> TestSpecification:
    return TestSpecification(
        id=row['id'], project_id=row['project_id'], code=row['code'], title=row['title'],
        preconditions=row['preconditions'] or '', lifecycle_status=LifecycleStatus(row['lifecycle_status']),
        version=row['version'], priority=Priority(row['priority']), test_type=TestType(row['test_type']),
        feature_id=row['feature_id'], schema_ref=row['schema_ref'], schema_version=row['schema_version'],
        attributes=row['attributes'] or {}, tags=tuple(row['tags'] or ()), steps=steps,
        source=Source(row['source'] or 'MANUAL'),
        created_by=row['created_by'], created_at=row['created_at'], updated_by=row['updated_by'],
        updated_at=row['updated_at'])
