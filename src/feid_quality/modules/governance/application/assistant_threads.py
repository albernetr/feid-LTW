"""The threads of the AI assistant: each person has one on each artifact."""
from __future__ import annotations

import datetime as dt
import uuid

from feid_quality.shared_kernel.errors import NotFound

from ..domain.assistant_thread import AssistantThread, ThreadSubject


def _new(*, owner_id: str, project_id: str, subject_type: ThreadSubject, subject_id: str, at: dt.datetime, **fields) -> AssistantThread:
    return AssistantThread(id=str(uuid.uuid4()), owner_id=owner_id, project_id=project_id, subject_type=subject_type,
                           subject_id=subject_id, created_at=at, updated_at=at, **fields)


def append(repository, *, turns: list[dict], remembers_by_default: bool, at: dt.datetime, **whose) -> AssistantThread | None:
    """Adds turns to the thread (made the first time); one that does not remember is left as it is."""
    found = repository.find(whose['owner_id'], whose['subject_type'], whose['subject_id'], to_change=True)
    if found is None:
        if not remembers_by_default:
            return None
        found = _new(**whose, at=at, turns=tuple(turns))
        repository.add(found)
    elif found.remembers:
        found = found.changed(at, turns=(*found.turns, *turns))
        repository.update(found)
    return found


def remember(repository, *, remembers: bool, turns: list[dict] | None, at: dt.datetime, **whose) -> AssistantThread:
    """Whether it keeps new turns; `turns`: what it has from now on (the conversation so far)."""
    found = repository.find(whose['owner_id'], whose['subject_type'], whose['subject_id'], to_change=True)
    if found is None:
        found = _new(**whose, at=at, remembers=remembers, turns=tuple(turns or ()))
        repository.add(found)
        return found
    found = found.changed(at, remembers=remembers, **({'turns': tuple(turns)} if turns is not None else {}))
    repository.update(found)
    return found


def trim(repository, *, keep_last: int, at: dt.datetime, owner_id: str, subject_type: ThreadSubject,
         subject_id: str) -> AssistantThread | None:
    found = repository.find(owner_id, subject_type, subject_id, to_change=True)
    if found is None or len(found.turns) <= keep_last:
        return found
    found = found.changed(at, turns=found.turns[len(found.turns) - keep_last:])
    repository.update(found)
    return found


def forget(repository, thread_id: str, *, owner_id: str) -> AssistantThread:
    found = repository.get(thread_id)
    if found is None or found.owner_id != owner_id:
        raise NotFound('Hilo del asistente inexistente', thread_id=thread_id)
    repository.delete(thread_id)
    return found
