"""SQL repository of suites: a suite is stored with its members as one aggregate."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.suite import MemberType, SuitePolicy, TestSuite, TestSuiteItem
from .tables import TEST_SUITE_ITEMS, TEST_SUITES

T, M = TEST_SUITES.c, TEST_SUITE_ITEMS.c


class SqlSuiteRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, suite_id: str) -> TestSuite | None:
        found = self._select(T.id == suite_id)
        return found[0] if found else None

    def list(self, project_id: str) -> list[TestSuite]:
        return self._select(T.project_id == project_id)

    def with_member(self, member_id: str) -> list[str]:
        return [r[0] for r in self._connection.execute(select(M.suite_id).where(M.member_id == member_id).distinct())]

    def add(self, suite: TestSuite) -> None:
        self._connection.execute(insert(TEST_SUITES).values(**_row(suite)))
        self._write_members(suite)

    def update(self, suite: TestSuite) -> None:
        self._connection.execute(update(TEST_SUITES).where(T.id == suite.id).values(**_row(suite)))
        self._connection.execute(delete(TEST_SUITE_ITEMS).where(M.suite_id == suite.id))
        self._write_members(suite)

    def delete(self, suite_id: str) -> None:
        self._connection.execute(delete(TEST_SUITE_ITEMS).where(M.suite_id == suite_id))
        self._connection.execute(delete(TEST_SUITES).where(T.id == suite_id))

    def _write_members(self, suite: TestSuite) -> None:
        if suite.members:
            self._connection.execute(insert(TEST_SUITE_ITEMS), [
                {'suite_id': suite.id, 'position': m.position, 'member_type': m.member_type.value,
                 'member_id': m.member_id} for m in suite.members])

    def _select(self, condition) -> list[TestSuite]:
        rows = self._connection.execute(select(TEST_SUITES).where(condition)
                                        .order_by(T.created_at.desc(), T.id)).mappings().all()
        if not rows:
            return []
        ids = [r['id'] for r in rows]
        members = defaultdict(list)
        for start in range(0, len(ids), 500):
            query = select(TEST_SUITE_ITEMS).where(M.suite_id.in_(ids[start:start + 500])).order_by(M.position)
            for m in self._connection.execute(query).mappings():
                members[m['suite_id']].append(TestSuiteItem(m['position'], MemberType(m['member_type']), m['member_id']))
        return [_suite(r, tuple(members[r['id']])) for r in rows]


def _row(s: TestSuite) -> dict:
    return {'id': s.id, 'project_id': s.project_id, 'title': s.title, 'version': s.version,
            'environment_id': s.environment_id, 'on_failure': s.on_failure.value, 'attributes': s.attributes,
            'created_by': s.created_by, 'created_at': s.created_at, 'updated_by': s.updated_by,
            'updated_at': s.updated_at}


def _suite(row, members) -> TestSuite:
    return TestSuite(
        id=row['id'], project_id=row['project_id'], title=row['title'], version=row['version'],
        environment_id=row['environment_id'], on_failure=SuitePolicy(row['on_failure']),
        attributes=row['attributes'] or {}, members=members, created_by=row['created_by'],
        created_at=row['created_at'], updated_by=row['updated_by'], updated_at=row['updated_at'])
