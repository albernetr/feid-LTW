"""Generic SQL table and repository of a record moved from the v1 as it was (see `shared_kernel/records.py`): one table
per kind of record, always with the same columns. Knows no module (R7): each module passes its table and its class."""
from __future__ import annotations

from sqlalchemy import Column, Connection, ForeignKey, Index, Table, Unicode, delete, insert, select, update

from .schema import METADATA, Json, Number, UtcTimestamp, json_checks

_FIELDS = ('id', 'project_id', 'name', 'attributes', 'revision', 'created_by', 'created_at', 'updated_by', 'updated_at')


def record_table(name: str) -> Table:
    """`id` up to 255 characters: some v1 ids are a name (a setting, a sequence) or a hash (an observed interface)."""
    return Table(
        name, METADATA,
        Column('id', Unicode(255), primary_key=True),
        Column('project_id', Unicode(36), ForeignKey('projects.id')),
        Column('name', Unicode(255), nullable=False, server_default=''),
        Column('attributes', Json, nullable=False, server_default='{}'),
        Column('revision', Number, nullable=False, server_default='1'),
        Column('created_by', Unicode(36), nullable=False),
        Column('created_at', UtcTimestamp, nullable=False),
        Column('updated_by', Unicode(36), nullable=False),
        Column('updated_at', UtcTimestamp, nullable=False),
        *json_checks('attributes', nullable=False),
        Index(None, 'project_id'),
    )


class SqlRecordRepository:
    def __init__(self, connection: Connection, table: Table, kind) -> None:
        self._connection, self._table, self._kind = connection, table, kind
        self._c = table.c

    def get(self, record_id: str):
        row = self._connection.execute(select(self._table).where(self._c.id == record_id)).mappings().first()
        return self._record(row) if row else None

    def list(self, project_id: str | None = None):
        """Newest first (as the v1 listed them)."""
        query = select(self._table).order_by(self._c.created_at.desc(), self._c.id)
        if project_id is not None:
            query = query.where(self._c.project_id == project_id)
        return [self._record(r) for r in self._connection.execute(query).mappings()]

    def add(self, record) -> None:
        self._connection.execute(insert(self._table).values(**self._row(record)))

    def update(self, record) -> None:
        self._connection.execute(update(self._table).where(self._c.id == record.id).values(**self._row(record)))

    def delete(self, record_id: str) -> None:
        self._connection.execute(delete(self._table).where(self._c.id == record_id))

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(self._table).where(self._c.project_id == project_id)).rowcount

    @staticmethod
    def _row(record) -> dict:
        return {name: getattr(record, name) for name in _FIELDS}

    def _record(self, row):
        values = {name: row[name] for name in _FIELDS}
        values.update(attributes=row['attributes'] or {}, name=row['name'] or '')
        return self._kind(**values)
