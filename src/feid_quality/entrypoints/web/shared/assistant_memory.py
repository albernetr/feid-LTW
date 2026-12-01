"""What a person talks about with the AI assistant on a requirement, a test case or a saved conversation: the design system's
`AssistantMemory` over the `governance.assistant_threads.*` capabilities. On something not saved yet it lasts as long as the
page, and is kept with it once it is saved."""
from __future__ import annotations

from feid_quality.entrypoints.web import session
from feid_quality.entrypoints.web.design_system.components.assistant import AssistantMemory, PageMemory

REQUIREMENT, TEST_SPECIFICATION, TEST_IMPLEMENTATION = 'REQUIREMENT', 'TEST_SPECIFICATION', 'TEST_IMPLEMENTATION'


class KeptMemory(AssistantMemory):
    def __init__(self, subject_type: str, subject_id: str, project_id: str, by_default: bool) -> None:
        self._subject = {'subject_type': subject_type, 'subject_id': subject_id}
        self._project_id, self._by_default = project_id, by_default

    def _ask(self, action: str, **data) -> dict:
        return session.invoke(f'governance.assistant_threads.{action}', {**self._subject, **data}, project_id=self._project_id)

    def load(self) -> list:
        return self._ask('get')['turns']

    def append(self, turn: dict) -> None:
        self._ask('append', turns=[turn], remembers_by_default=self._by_default)

    def trim(self, keep_last: int) -> None:
        self._ask('trim', keep_last=keep_last)

    def remembers(self) -> bool:
        found = self._ask('get')
        return found['remembers'] if found['exists'] else self._by_default

    def remember(self, value: bool, turns: list) -> None:
        self._ask('remember', remembers=value, turns=list(turns) if value else None)


def memory_of(subject_type: str, subject_id: str | None, project_id: str, *, by_default: bool = True) -> AssistantMemory:
    """`subject_id`: none while it is not saved."""
    return KeptMemory(subject_type, subject_id, project_id, by_default) if subject_id else PageMemory(by_default)


def keep_new(talked: tuple | None, subject_type: str, subject_id: str, project_id: str) -> None:
    """`talked`: (memory, thread) of the page where it was just saved. Losing it is no reason to undo the save."""
    try:
        if talked:
            keep(*talked, subject_type, subject_id, project_id)
    except ValueError as exc:
        session.notify_next(f'No se guardó lo hablado con el asistente: {exc}', type='warning')


def keep(memory: AssistantMemory, thread: list, subject_type: str, subject_id: str, project_id: str, *,
         by_default: bool = True) -> AssistantMemory:
    """What was talked about before it was saved, now on it."""
    kept = memory_of(subject_type, subject_id, project_id, by_default=by_default)
    if memory.remembers() != by_default or (memory.remembers() and thread):
        kept.remember(memory.remembers(), thread)
    return kept
