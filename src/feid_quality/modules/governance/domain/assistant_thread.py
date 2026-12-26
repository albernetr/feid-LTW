"""`AssistantThread` (CR-29): what one person has talked about with the AI assistant on one artifact. Only they see it, and
it goes with the artifact."""
from __future__ import annotations

import dataclasses
import datetime as dt
from enum import Enum

from feid_quality.shared_kernel.errors import InvalidValue

MAX_TURNS = 500             # the oldest ones are left behind
MAX_TEXT = 100_000
WHO = ('user', 'assistant', 'note')       # a note: what happened meanwhile (what was applied, what a send returned)


class ThreadSubject(str, Enum):
    REQUIREMENT = 'REQUIREMENT'
    TEST_SPECIFICATION = 'TEST_SPECIFICATION'
    TEST_IMPLEMENTATION = 'TEST_IMPLEMENTATION'     # a saved conversation with a bot


def checked_turns(turns) -> tuple[dict, ...]:
    """`{who, text}` per turn, in order."""
    for turn in turns:
        if turn.get('who') not in WHO or not isinstance(turn.get('text'), str):
            raise InvalidValue('Un turno del asistente es quién lo dijo (user, assistant o note) y su texto')
        if len(turn['text']) > MAX_TEXT:
            raise InvalidValue(f'Un turno del asistente admite hasta {MAX_TEXT} caracteres')
    return tuple({'who': turn['who'], 'text': turn['text']} for turn in turns)[-MAX_TURNS:]


@dataclasses.dataclass(frozen=True)
class AssistantThread:
    id: str
    owner_id: str
    project_id: str
    subject_type: ThreadSubject
    subject_id: str
    created_at: dt.datetime
    updated_at: dt.datetime
    remembers: bool = True          # whether it keeps new turns; what it already has stays either way
    turns: tuple[dict, ...] = ()
    revision: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, 'turns', checked_turns(self.turns))

    def changed(self, at: dt.datetime, **fields) -> AssistantThread:
        return dataclasses.replace(self, **fields, updated_at=at, revision=self.revision + 1)
