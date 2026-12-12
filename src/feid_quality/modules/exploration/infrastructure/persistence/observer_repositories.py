"""SQL repositories of the Observador: its taps, the interfaces it learnt and the executions it learnt from."""
from __future__ import annotations

import dataclasses

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.mock import Mock
from ...domain.observed_interface import ObservedInterface
from ...domain.tap import Tap
from .tables import MOCKS, OBSERVED_EXECUTIONS, OBSERVED_INTERFACES, TAPS


class _Repository:
    table, kind = None, None

    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def _one(self, *where):
        row = self._connection.execute(select(self.table).where(*where)).mappings().first()
        return self._entity(row) if row else None

    def _entity(self, row):
        return self.kind(**{f.name: row[f.name] for f in dataclasses.fields(self.kind)})

    def get(self, entity_id: str):
        return self._one(self.table.c.id == entity_id)

    def list(self, project_id: str | None = None) -> list:
        """Newest first; without a project, all of them."""
        query = select(self.table).order_by(self.table.c.created_at.desc(), self.table.c.id)
        if project_id is not None:
            query = query.where(self.table.c.project_id == project_id)
        return [self._entity(row) for row in self._connection.execute(query).mappings()]

    def add(self, entity) -> None:
        self._connection.execute(insert(self.table).values(**dataclasses.asdict(entity)))

    def update(self, entity) -> None:
        self._connection.execute(update(self.table).where(self.table.c.id == entity.id).values(**dataclasses.asdict(entity)))

    def delete(self, entity_id: str) -> None:
        self._connection.execute(delete(self.table).where(self.table.c.id == entity_id))

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(self.table).where(self.table.c.project_id == project_id)).rowcount


class SqlTapRepository(_Repository):
    table, kind = TAPS, Tap

    def on_port(self, port: int) -> Tap | None:
        return self._one(TAPS.c.listen_port == port)


class SqlMockRepository(_Repository):
    table, kind = MOCKS, Mock

    def on_port(self, port: int) -> Mock | None:
        return self._one(MOCKS.c.listen_port == port)


class SqlInterfaceRepository(_Repository):
    table, kind = OBSERVED_INTERFACES, ObservedInterface


class SqlObservedExecutions:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def of(self, project_id: str) -> set[str]:
        return set(self._connection.scalars(select(OBSERVED_EXECUTIONS.c.execution_id)
                                            .where(OBSERVED_EXECUTIONS.c.project_id == project_id)))

    def add(self, project_id: str, execution_ids: list[str]) -> None:
        if execution_ids:
            self._connection.execute(insert(OBSERVED_EXECUTIONS),
                                     [{'project_id': project_id, 'execution_id': i} for i in execution_ids])

    def delete_for_project(self, project_id: str) -> None:
        self._connection.execute(delete(OBSERVED_EXECUTIONS).where(OBSERVED_EXECUTIONS.c.project_id == project_id))
