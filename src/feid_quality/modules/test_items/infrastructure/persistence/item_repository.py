"""SQL repository of test items."""
from __future__ import annotations

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.item import TestItem, TestItemKind
from .tables import TEST_ITEMS

T = TEST_ITEMS.c
_FIELDS = ('id', 'project_id', 'parent_id', 'name', 'description', 'definition', 'revision', 'created_by',
           'created_at', 'updated_by', 'updated_at')


class SqlTestItemRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, item_id: str) -> TestItem | None:
        row = self._connection.execute(select(TEST_ITEMS).where(T.id == item_id)).mappings().first()
        return _item(row) if row else None

    def list(self, project_id: str | None = None, kind: TestItemKind | None = None) -> list[TestItem]:
        """Newest first (as the v1 listed them)."""
        query = select(TEST_ITEMS).order_by(T.created_at.desc(), T.id)
        if project_id is not None:
            query = query.where(T.project_id == project_id)
        if kind is not None:
            query = query.where(T.kind == kind.value)
        return [_item(r) for r in self._connection.execute(query).mappings()]

    def add(self, item: TestItem) -> None:
        self._connection.execute(insert(TEST_ITEMS).values(**_row(item)))

    def update(self, item: TestItem) -> None:
        self._connection.execute(update(TEST_ITEMS).where(T.id == item.id).values(**_row(item)))

    def delete(self, item_id: str) -> None:
        self._connection.execute(update(TEST_ITEMS).where(T.parent_id == item_id).values(parent_id=None))
        self._connection.execute(delete(TEST_ITEMS).where(T.id == item_id))

    def delete_for_project(self, project_id: str) -> int:
        self._connection.execute(update(TEST_ITEMS).where(T.project_id == project_id).values(parent_id=None))
        return self._connection.execute(delete(TEST_ITEMS).where(T.project_id == project_id)).rowcount


def _row(i: TestItem) -> dict:
    values = {name: getattr(i, name) for name in _FIELDS}
    values['kind'] = i.kind.value
    return values


def _item(row) -> TestItem:
    values = {name: row[name] for name in _FIELDS}
    values.update(kind=TestItemKind(row['kind']), definition=row['definition'] or {},
                  description=row['description'] or '')
    return TestItem(**values)
