"""Exploration use cases (E6.2b-2a): the workbench history. A send that is not saved as an implementation becomes a
record of its owner's session for that project (or of the loose one, without project)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.session import (
    MAX_RECORDS, ExplorationRecord, ExplorationSession, SessionKind, SessionScope, to_discard, trim_response)


def _kind(kind: str | SessionKind) -> SessionKind:
    try:
        return SessionKind(kind)
    except ValueError:
        raise InvalidValue('Tipo de sesión de exploración inválido')


def open_session(repository, *, owner_id: str, project_id: str | None, kind: str | SessionKind,
                 at: dt.datetime) -> ExplorationSession:
    """The owner's open personal session of that kind in that project, created on first use."""
    kind = _kind(kind)
    for found in repository.find_sessions(owner_id=owner_id, project_ids=(project_id,), kind=kind):
        if found.scope is SessionScope.USER:
            return found
    session = ExplorationSession(id=str(uuid.uuid4()), owner_id=owner_id, project_id=project_id, kind=kind,
                                 started_at=at, last_activity_at=at)
    repository.add_session(session)
    return session


def record(repository, *, owner_id: str, project_id: str | None, request: dict, response: dict | None = None,
           summary: dict | None = None, at: dt.datetime, kind: str | SessionKind = SessionKind.HTTP,
           keep: int = MAX_RECORDS, id: str | None = None) -> ExplorationRecord:
    if not isinstance(request, dict) or not request:
        raise InvalidValue('El registro necesita lo que se envió')
    session = open_session(repository, owner_id=owner_id, project_id=project_id, kind=kind, at=at)
    item = ExplorationRecord(id=id or str(uuid.uuid4()), session_id=session.id,
                             position=repository.next_position(session.id), occurred_at=at, request=request,
                             response=trim_response(response or {}), summary=dict(summary or {}))
    repository.add_record(item)
    repository.update_session(dataclasses.replace(session, last_activity_at=at))
    for old in to_discard(repository.records([session.id]), keep):
        repository.delete_record(old.id)
    return item


def owned(repository, record_id: str, owner_id: str) -> tuple[ExplorationRecord, ExplorationSession]:
    found = repository.get_record(record_id)
    session = repository.get_session(found.session_id) if found else None
    if session is None or session.owner_id != owner_id:
        raise NotFound('Registro de exploración inexistente', record_id=record_id)
    return found, session


def history(repository, *, owner_id: str, project_id: str | None, include_loose: bool = True, query: str = '',
            limit: int = 200, kind: str | SessionKind | None = SessionKind.HTTP) -> list[tuple[ExplorationRecord, ExplorationSession]]:
    """The owner's records in that project (and the loose ones), newest first; `kind=None` for every kind."""
    projects = tuple({project_id, None} if include_loose else {project_id})
    sessions = {s.id: s for s in repository.find_sessions(owner_id=owner_id, project_ids=projects,
                                                          kind=None if kind is None else _kind(kind))}
    found = sorted((r for r in repository.records(list(sessions)) if r.matches(query)),
                   key=lambda r: r.occurred_at, reverse=True)
    return [(r, sessions[r.session_id]) for r in found[:max(0, limit)]]


def set_star(repository, record_id: str, *, owner_id: str, starred: bool) -> ExplorationRecord:
    found, _ = owned(repository, record_id, owner_id)
    updated = dataclasses.replace(found, starred=bool(starred))
    repository.update_record(updated)
    return updated


def delete_record(repository, record_id: str, *, owner_id: str) -> ExplorationRecord:
    found, _ = owned(repository, record_id, owner_id)
    repository.delete_record(found.id)
    return found


def clear(repository, *, owner_id: str, project_id: str | None, include_loose: bool = True,
          kind: str | SessionKind | None = None) -> int:
    """Deletes the owner's unstarred records there (of one kind, or of every kind); starred ones stay."""
    removed = 0
    for item, _ in history(repository, owner_id=owner_id, project_id=project_id, include_loose=include_loose,
                           limit=10 ** 9, kind=kind):
        if not item.starred:
            repository.delete_record(item.id)
            removed += 1
    return removed


def delete_for_project(repository, project_id: str) -> int:
    found = repository.find_sessions(project_ids=(project_id,))
    for session in found:
        repository.delete_session(session.id)
    return len(found)


def migrate(repository, session: ExplorationSession, records: list[ExplorationRecord]) -> str:
    """One-time migration: the session (by id) with exactly these records."""
    current = repository.get_session(session.id)
    if current is None:
        repository.add_session(session)
        outcome = 'new'
    else:
        repository.update_session(session)
        outcome = 'updated'
    for item in records:
        if repository.get_record(item.id) is None:
            repository.add_record(item)
        else:
            repository.update_record(item)
    return outcome
