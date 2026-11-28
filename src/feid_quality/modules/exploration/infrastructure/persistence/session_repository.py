"""SQL repository of exploration sessions and their records."""
from __future__ import annotations

from sqlalchemy import Connection, delete, func, insert, select, update

from ...domain.session import ExplorationRecord, ExplorationSession, SessionKind, SessionScope, SessionStatus
from .tables import EXPLORATION_RECORDS, EXPLORATION_SESSIONS

S, R = EXPLORATION_SESSIONS.c, EXPLORATION_RECORDS.c
_SESSION_FIELDS = ('id', 'owner_id', 'project_id', 'title', 'environment_id', 'test_item_id', 'started_at',
                   'last_activity_at', 'attributes')
_RECORD_FIELDS = ('id', 'session_id', 'position', 'occurred_at', 'request', 'response', 'summary', 'starred', 'note')


class SqlSessionRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    # sessions
    def get_session(self, session_id: str) -> ExplorationSession | None:
        row = self._connection.execute(select(EXPLORATION_SESSIONS).where(S.id == session_id)).mappings().first()
        return _session(row) if row else None

    def find_sessions(self, *, owner_id: str | None = None, project_ids: tuple | None = None,
                      kind: SessionKind | None = None) -> list[ExplorationSession]:
        """`project_ids` may hold None (the loose sessions, without project)."""
        query = select(EXPLORATION_SESSIONS).order_by(S.started_at, S.id)
        if owner_id is not None:
            query = query.where(S.owner_id == owner_id)
        if kind is not None:
            query = query.where(S.kind == kind.value)
        if project_ids is not None:
            known = [p for p in project_ids if p is not None]
            condition = S.project_id.in_(known) if known else None
            if None in project_ids:
                condition = S.project_id.is_(None) if condition is None else condition | S.project_id.is_(None)
            query = query.where(condition) if condition is not None else query.where(S.id.is_(None))
        return [_session(r) for r in self._connection.execute(query).mappings()]

    def add_session(self, session: ExplorationSession) -> None:
        self._connection.execute(insert(EXPLORATION_SESSIONS).values(**_session_row(session)))

    def update_session(self, session: ExplorationSession) -> None:
        self._connection.execute(update(EXPLORATION_SESSIONS).where(S.id == session.id).values(**_session_row(session)))

    def delete_session(self, session_id: str) -> None:
        self._connection.execute(delete(EXPLORATION_RECORDS).where(R.session_id == session_id))
        self._connection.execute(delete(EXPLORATION_SESSIONS).where(S.id == session_id))

    # records
    def get_record(self, record_id: str) -> ExplorationRecord | None:
        row = self._connection.execute(select(EXPLORATION_RECORDS).where(R.id == record_id)).mappings().first()
        return _record(row) if row else None

    def records(self, session_ids: list[str]) -> list[ExplorationRecord]:
        """Newest first."""
        if not session_ids:
            return []
        query = (select(EXPLORATION_RECORDS).where(R.session_id.in_(session_ids))
                 .order_by(R.occurred_at.desc(), R.position.desc()))
        return [_record(r) for r in self._connection.execute(query).mappings()]

    def next_position(self, session_id: str) -> int:
        found = self._connection.execute(select(func.max(R.position)).where(R.session_id == session_id)).scalar()
        return (found or 0) + 1

    def add_record(self, record: ExplorationRecord) -> None:
        self._connection.execute(insert(EXPLORATION_RECORDS).values(**_record_row(record)))

    def update_record(self, record: ExplorationRecord) -> None:
        self._connection.execute(update(EXPLORATION_RECORDS).where(R.id == record.id).values(**_record_row(record)))

    def delete_record(self, record_id: str) -> None:
        self._connection.execute(delete(EXPLORATION_RECORDS).where(R.id == record_id))


def _session_row(s: ExplorationSession) -> dict:
    values = {name: getattr(s, name) for name in _SESSION_FIELDS}
    values.update(scope=s.scope.value, kind=s.kind.value, status=s.status.value)
    return values


def _session(row) -> ExplorationSession:
    values = {name: row[name] for name in _SESSION_FIELDS}
    values.update(scope=SessionScope(row['scope']), kind=SessionKind(row['kind']), status=SessionStatus(row['status']),
                  attributes=row['attributes'] or {}, title=row['title'] or '')
    return ExplorationSession(**values)


def _record_row(r: ExplorationRecord) -> dict:
    return {name: getattr(r, name) for name in _RECORD_FIELDS}


def _record(row) -> ExplorationRecord:
    values = {name: row[name] for name in _RECORD_FIELDS}
    values.update(starred=bool(row['starred']), response=row['response'] or {}, summary=row['summary'] or {},
                  note=row['note'] or '')
    return ExplorationRecord(**values)
