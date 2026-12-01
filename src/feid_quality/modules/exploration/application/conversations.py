"""Adding what was explored of a conversation to its map."""
from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from ..domain.conversation import ConversationExploration, ConversationTurn


def record_path(repository, *, project_id: str, implementation_id: str, path: list[ConversationTurn], workflow_id: str | None,
                instructions: str | None, data_goals: list[str] | None, by: str, at: dt.datetime) -> ConversationExploration | None:
    """The map with that path (made the first time); an empty path changes nothing."""
    found = repository.of(implementation_id, to_change=True)
    if not path:
        return found
    current = found or ConversationExploration(id=str(uuid.uuid4()), project_id=project_id, implementation_id=implementation_id,
                                               created_by=by, created_at=at, updated_by=by, updated_at=at)
    after = dataclasses.replace(
        current.explored(path, workflow_id), instructions=(instructions or '').strip() or current.instructions,
        data_goals=tuple(data_goals or ()) or current.data_goals, updated_by=by, updated_at=at,
        revision=current.revision + (found is not None))
    repository.save(after, found)
    return after
