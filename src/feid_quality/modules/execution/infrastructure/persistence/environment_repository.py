"""SQL repository of environments (CR-7)."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.environment import Environment
from .tables import ENVIRONMENTS

E = ENVIRONMENTS.c
_FIELDS = ('id', 'project_id', 'name', 'base_url', 'ui_base_url', 'variables', 'auth', 'attributes', 'revision',
           'created_by', 'created_at', 'updated_by', 'updated_at')


class SqlEnvironmentRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, environment_id: str) -> Environment | None:
        row = self._connection.execute(select(ENVIRONMENTS).where(E.id == environment_id)).mappings().first()
        return _environment(row) if row else None

    def list(self, project_id: str | None = None) -> list[Environment]:
        """Newest first (as the v1 listed them)."""
        query = select(ENVIRONMENTS).order_by(E.created_at.desc(), E.id)
        if project_id is not None:
            query = query.where(E.project_id == project_id)
        return [_environment(r) for r in self._connection.execute(query).mappings()]

    def add(self, environment: Environment) -> None:
        self._connection.execute(insert(ENVIRONMENTS).values(**_row(environment)))

    def update(self, environment: Environment) -> None:
        self._connection.execute(update(ENVIRONMENTS).where(E.id == environment.id).values(**_row(environment)))

    def delete(self, environment_id: str) -> None:
        self._connection.execute(delete(ENVIRONMENTS).where(E.id == environment_id))

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(ENVIRONMENTS).where(E.project_id == project_id)).rowcount


def _row(e: Environment) -> dict:
    return {name: getattr(e, name) for name in _FIELDS}


def _environment(row) -> Environment:
    values = {name: row[name] for name in _FIELDS}
    values.update(variables=row['variables'] or {}, auth=row['auth'] or {}, attributes=row['attributes'] or {},
                  base_url=row['base_url'] or '', ui_base_url=row['ui_base_url'] or '')
    return Environment(**values)
