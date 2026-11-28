"""Public facade of `exploration`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import sessions as _sessions
from .domain.session import (
    MAX_BODY_STORED, MAX_RECORDS, ExplorationRecord, ExplorationSession, SessionKind, SessionScope, SessionStatus,
    to_discard, trim_response)
from .infrastructure.persistence.session_repository import SqlSessionRepository

__all__ = [
    'MAX_BODY_STORED', 'MAX_RECORDS', 'ExplorationRecord', 'ExplorationSession', 'SessionKind', 'SessionScope',
    'SessionStatus', 'to_discard', 'trim_response', 'record', 'history', 'get_record', 'get_session', 'set_star',
    'owned_record', 'delete_record', 'clear_history', 'delete_for_project', 'migrate_session',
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
    return _sessions.delete_for_project(SqlSessionRepository(connection), project_id)


def migrate_session(connection: Connection, session: ExplorationSession, records: list[ExplorationRecord]) -> str:
    return _sessions.migrate(SqlSessionRepository(connection), session, records)
