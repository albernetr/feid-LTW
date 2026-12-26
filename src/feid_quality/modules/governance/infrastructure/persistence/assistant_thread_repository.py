"""SQL repository of the threads of the AI assistant."""
from __future__ import annotations

import dataclasses

from sqlalchemy import Connection, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from feid_quality.platform.persistence.engine import to_change as locked
from feid_quality.shared_kernel.errors import Conflict

from ...domain.assistant_thread import AssistantThread, ThreadSubject
from .tables import ASSISTANT_THREADS

T = ASSISTANT_THREADS.c
_FIELDS = [f.name for f in dataclasses.fields(AssistantThread)]


class SqlAssistantThreadRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, thread_id: str) -> AssistantThread | None:
        row = self._connection.execute(select(ASSISTANT_THREADS).where(T.id == thread_id)).mappings().first()
        return _thread(row) if row else None

    def find(self, owner_id: str, subject_type: ThreadSubject, subject_id: str, *, to_change: bool = False) -> AssistantThread | None:
        query = select(ASSISTANT_THREADS).where(T.owner_id == owner_id, T.subject_type == subject_type.value,
                                                T.subject_id == subject_id)
        row = self._connection.execute(locked(query, ASSISTANT_THREADS) if to_change else query).mappings().first()
        return _thread(row) if row else None

    def of(self, owner_id: str) -> list[AssistantThread]:
        """The last one used first."""
        query = select(ASSISTANT_THREADS).where(T.owner_id == owner_id).order_by(T.updated_at.desc(), T.id)
        return [_thread(row) for row in self._connection.execute(query).mappings()]

    def add(self, thread: AssistantThread) -> None:
        try:
            with self._connection.begin_nested():
                self._connection.execute(insert(ASSISTANT_THREADS).values(**_row(thread)))
        except IntegrityError as exc:
            raise Conflict('Esta conversación con el asistente se acaba de empezar en otra ventana') from exc

    def update(self, thread: AssistantThread) -> None:
        self._connection.execute(update(ASSISTANT_THREADS).where(T.id == thread.id).values(**_row(thread)))

    def delete(self, thread_id: str) -> None:
        self._connection.execute(delete(ASSISTANT_THREADS).where(T.id == thread_id))

    def delete_of(self, owner_id: str) -> int:
        return self._connection.execute(delete(ASSISTANT_THREADS).where(T.owner_id == owner_id)).rowcount

    def delete_about(self, subject_type: ThreadSubject, subject_id: str) -> int:
        return self._connection.execute(delete(ASSISTANT_THREADS).where(T.subject_type == subject_type.value,
                                                                        T.subject_id == subject_id)).rowcount

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(ASSISTANT_THREADS).where(T.project_id == project_id)).rowcount


def _row(thread: AssistantThread) -> dict:
    return {**{name: getattr(thread, name) for name in _FIELDS}, 'subject_type': thread.subject_type.value,
            'turns': list(thread.turns)}


def _thread(row) -> AssistantThread:
    return AssistantThread(**{**{name: row[name] for name in _FIELDS}, 'subject_type': ThreadSubject(row['subject_type']),
                              'remembers': bool(row['remembers']), 'turns': tuple(row['turns'] or ())})
