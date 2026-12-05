"""SQL repository of collections and their items (E6.2b-2f)."""
from __future__ import annotations

from sqlalchemy import Connection, delete, func, insert, or_, select, update

from ...domain.collection import Collection, CollectionItem
from ...domain.session import SessionKind, SessionScope
from .tables import EXPLORATION_COLLECTION_ITEMS, EXPLORATION_COLLECTIONS

C, I = EXPLORATION_COLLECTIONS.c, EXPLORATION_COLLECTION_ITEMS.c
_COLLECTION_FIELDS = ('id', 'owner_id', 'project_id', 'title', 'description', 'created_at', 'updated_at', 'attributes')
_ITEM_FIELDS = ('id', 'collection_id', 'position', 'title', 'request', 'response', 'summary', 'note',
                'source_record_id', 'converted_to', 'created_by', 'created_at', 'updated_at', 'folder')


class SqlCollectionRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    # collections
    def get_collection(self, collection_id: str) -> Collection | None:
        row = self._connection.execute(select(EXPLORATION_COLLECTIONS).where(C.id == collection_id)).mappings().first()
        return _collection(row) if row else None

    def visible(self, *, actor_id: str, project_id: str | None, include_loose: bool = True) -> list[Collection]:
        """The project's shared collections and the actor's own there (and, if asked, the actor's loose ones)."""
        mine = C.owner_id == actor_id
        conditions = []
        if project_id:
            conditions.append((C.project_id == project_id) & ((C.scope == SessionScope.PROJECT.value) | mine))
        if include_loose or not project_id:
            conditions.append(C.project_id.is_(None) & mine)
        query = select(EXPLORATION_COLLECTIONS).where(or_(*conditions)).order_by(C.title, C.created_at)
        return [_collection(r) for r in self._connection.execute(query).mappings()]

    def for_project(self, project_id: str) -> list[Collection]:
        query = select(EXPLORATION_COLLECTIONS).where(C.project_id == project_id)
        return [_collection(r) for r in self._connection.execute(query).mappings()]

    def add_collection(self, collection: Collection) -> None:
        self._connection.execute(insert(EXPLORATION_COLLECTIONS).values(**_collection_row(collection)))

    def update_collection(self, collection: Collection) -> None:
        self._connection.execute(update(EXPLORATION_COLLECTIONS).where(C.id == collection.id)
                                 .values(**_collection_row(collection)))

    def delete_collection(self, collection_id: str) -> None:
        self._connection.execute(delete(EXPLORATION_COLLECTION_ITEMS).where(I.collection_id == collection_id))
        self._connection.execute(delete(EXPLORATION_COLLECTIONS).where(C.id == collection_id))

    # items
    def get_item(self, item_id: str) -> CollectionItem | None:
        row = self._connection.execute(select(EXPLORATION_COLLECTION_ITEMS).where(I.id == item_id)).mappings().first()
        return _item(row) if row else None

    def items(self, collection_ids: list[str]) -> list[CollectionItem]:
        """In their collection's order."""
        if not collection_ids:
            return []
        query = (select(EXPLORATION_COLLECTION_ITEMS).where(I.collection_id.in_(collection_ids))
                 .order_by(I.collection_id, I.position))
        return [_item(r) for r in self._connection.execute(query).mappings()]

    def next_position(self, collection_id: str) -> int:
        found = self._connection.execute(select(func.max(I.position)).where(I.collection_id == collection_id)).scalar()
        return (found or 0) + 1

    def add_item(self, item: CollectionItem) -> None:
        self._connection.execute(insert(EXPLORATION_COLLECTION_ITEMS).values(**_item_row(item)))

    def update_item(self, item: CollectionItem) -> None:
        self._connection.execute(update(EXPLORATION_COLLECTION_ITEMS).where(I.id == item.id).values(**_item_row(item)))

    def delete_item(self, item_id: str) -> None:
        self._connection.execute(delete(EXPLORATION_COLLECTION_ITEMS).where(I.id == item_id))


def _collection_row(c: Collection) -> dict:
    values = {name: getattr(c, name) for name in _COLLECTION_FIELDS}
    values['scope'] = c.scope.value
    return values


def _collection(row) -> Collection:
    values = {name: row[name] for name in _COLLECTION_FIELDS}
    values.update(scope=SessionScope(row['scope']), attributes=row['attributes'] or {},
                  description=row['description'] or '')
    return Collection(**values)


def _item_row(i: CollectionItem) -> dict:
    values = {name: getattr(i, name) for name in _ITEM_FIELDS}
    values['kind'] = i.kind.value
    return values


def _item(row) -> CollectionItem:
    values = {name: row[name] for name in _ITEM_FIELDS}
    values.update(kind=SessionKind(row['kind']), response=row['response'] or {}, summary=row['summary'] or {},
                  note=row['note'] or '', folder=row['folder'] or '')
    return CollectionItem(**values)
