"""Public facade of `exploration`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import collections as _collections
from .application import sessions as _sessions
from .domain.collection import Collection, CollectionItem
from .domain.session import (
    MAX_BODY_STORED, MAX_RECORDS, ExplorationRecord, ExplorationSession, SessionKind, SessionScope, SessionStatus,
    to_discard, trim_response)
from .infrastructure.persistence.collection_repository import SqlCollectionRepository
from .infrastructure.persistence.session_repository import SqlSessionRepository

__all__ = [
    'MAX_BODY_STORED', 'MAX_RECORDS', 'ExplorationRecord', 'ExplorationSession', 'SessionKind', 'SessionScope',
    'SessionStatus', 'to_discard', 'trim_response', 'record', 'history', 'get_record', 'get_session', 'set_star',
    'owned_record', 'delete_record', 'clear_history', 'delete_for_project', 'migrate_session',
    'Collection', 'CollectionItem', 'create_collection', 'collections', 'get_collection', 'update_collection',
    'delete_collection', 'add_item', 'get_item', 'update_item', 'delete_item',
]


def record(connection: Connection, **fields) -> ExplorationRecord:
    return _sessions.record(SqlSessionRepository(connection), **fields)


def history(connection: Connection, **filters) -> list[tuple[ExplorationRecord, ExplorationSession]]:
    return _sessions.history(SqlSessionRepository(connection), **filters)


def get_record(connection: Connection, record_id: str) -> ExplorationRecord | None:
    return SqlSessionRepository(connection).get_record(record_id)


def get_session(connection: Connection, session_id: str) -> ExplorationSession | None:
    return SqlSessionRepository(connection).get_session(session_id)


def owned_record(connection: Connection, record_id: str, owner_id: str):
    return _sessions.owned(SqlSessionRepository(connection), record_id, owner_id)


def set_star(connection: Connection, record_id: str, **fields) -> ExplorationRecord:
    return _sessions.set_star(SqlSessionRepository(connection), record_id, **fields)


def delete_record(connection: Connection, record_id: str, **fields) -> ExplorationRecord:
    return _sessions.delete_record(SqlSessionRepository(connection), record_id, **fields)


def clear_history(connection: Connection, **fields) -> int:
    return _sessions.clear(SqlSessionRepository(connection), **fields)


def delete_for_project(connection: Connection, project_id: str) -> int:
    """The project's history sessions and collections; answers how many sessions went."""
    _collections.delete_for_project(SqlCollectionRepository(connection), project_id)
    return _sessions.delete_for_project(SqlSessionRepository(connection), project_id)


def migrate_session(connection: Connection, session: ExplorationSession, records: list[ExplorationRecord]) -> str:
    return _sessions.migrate(SqlSessionRepository(connection), session, records)


# --------------------------------------------------------------------------- collections (E6.2b-2f)

def create_collection(connection: Connection, **fields) -> Collection:
    return _collections.create(SqlCollectionRepository(connection), **fields)


def collections(connection: Connection, **filters) -> list[tuple[Collection, list[CollectionItem]]]:
    return _collections.visible(SqlCollectionRepository(connection), **filters)


def get_collection(connection: Connection, collection_id: str, actor_id: str, project_id: str | None) -> Collection:
    return _collections.collection_for(SqlCollectionRepository(connection), collection_id, actor_id, project_id)


def update_collection(connection: Connection, collection_id: str, **fields) -> Collection:
    return _collections.update(SqlCollectionRepository(connection), collection_id, **fields)


def delete_collection(connection: Connection, collection_id: str, **fields) -> Collection:
    return _collections.delete(SqlCollectionRepository(connection), collection_id, **fields)


def add_item(connection: Connection, **fields) -> CollectionItem:
    return _collections.add_item(SqlCollectionRepository(connection), **fields)


def get_item(connection: Connection, item_id: str, actor_id: str, project_id: str | None):
    return _collections.item_for(SqlCollectionRepository(connection), item_id, actor_id, project_id)


def update_item(connection: Connection, item_id: str, **fields) -> CollectionItem:
    return _collections.update_item(SqlCollectionRepository(connection), item_id, **fields)


def delete_item(connection: Connection, item_id: str, **fields) -> CollectionItem:
    return _collections.delete_item(SqlCollectionRepository(connection), item_id, **fields)
