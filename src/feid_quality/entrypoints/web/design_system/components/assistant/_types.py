"""Assistant types. A turn is `{'who': 'user'|'assistant', 'text': str}`. A thread (`thread_key`) groups the
turns of one conversation; the host page chooses the key (usually `f'{profile.name}:{entity_id}'`)."""
import abc
import dataclasses
from typing import Awaitable, Callable, List, Optional, Tuple


@dataclasses.dataclass(frozen=True)
class AssistantIntent:
    """One of the things the assistant knows how to do on a page. `assistant_panel` walks the intents in order
    and uses the first whose `keywords` appear in the (lower-cased) text or whose `also_match(text)` is true;
    `handler(text)` does the work and returns the reply."""
    keywords: Tuple[str, ...]
    handler: Callable[[str], Awaitable[str]]
    also_match: Optional[Callable[[str], bool]] = None


@dataclasses.dataclass
class AssistantProfile:
    """What a page declares so `assistant_panel` knows how to behave.

    - `catch`: exception types shown as a "No pude: {exc}" turn instead of propagating.
    - `fallback`: called with `(text, history)` (the thread BEFORE the turn being answered) when no intent
      matched, typically a free conversation with the model."""
    name: str
    placeholder: str
    empty_hint: str
    tooltip: str = ''
    intents: List[AssistantIntent] = dataclasses.field(default_factory=list)
    fallback: Optional[Callable[[str, list], Awaitable[str]]] = None
    catch: Tuple[type, ...] = (ValueError,)


class MemoryAdapter(abc.ABC):
    """Persistence of conversation threads by `thread_key`. The abstract operations are the minimum contract
    of any backend; `append`/`compact`/`clear` are already solved here in terms of them.

    `is_enabled`/`set_enabled` govern whether THAT thread is persisted: disabled does not delete what was
    there, new turns are just not added."""

    @abc.abstractmethod
    def load(self, thread_key: str) -> list:
        """The thread's turns, in order; `[]` when it does not exist yet."""

    @abc.abstractmethod
    def save(self, thread_key: str, turns: list) -> None:
        """Replaces the stored turns of this thread (upsert)."""

    @abc.abstractmethod
    def delete(self, thread_key: str) -> None:
        """Deletes the whole thread record (turns and enabled state)."""

    @abc.abstractmethod
    def is_enabled(self, thread_key: str, default: bool = True) -> bool:
        """Whether this thread keeps receiving new turns; `default` for a thread that does not exist yet."""

    @abc.abstractmethod
    def set_enabled(self, thread_key: str, value: bool) -> None:
        ...

    @abc.abstractmethod
    def list_threads(self) -> list:
        """Every known thread: `[{'id': thread_key, 'enabled': bool, 'turn_count': int, 'updated_at': str}]`."""

    @abc.abstractmethod
    def clear_all(self) -> None:
        """Deletes ALL threads; meant to sit behind a strong confirmation."""

    def append(self, thread_key: str, turn: dict) -> None:
        self.save(thread_key, self.load(thread_key) + [turn])

    def compact(self, thread_key: str, keep_last: int = 20) -> None:
        """Plain trim to the last `keep_last` turns, on purpose without summarizing."""
        turns = self.load(thread_key)
        if len(turns) > keep_last:
            self.save(thread_key, turns[-keep_last:])

    def clear(self, thread_key: str) -> None:
        self.delete(thread_key)


class InMemoryAdapter(MemoryAdapter):
    """Process-memory reference for tests and demos; lost on restart. Not for real pages."""

    def __init__(self):
        self._data = {}   # thread_key -> {'turns': [...], 'enabled': bool, 'updated_at': str}

    def load(self, thread_key):
        return list(self._data.get(thread_key, {}).get('turns', []))

    def save(self, thread_key, turns):
        import datetime
        entry = self._data.setdefault(thread_key, {'enabled': True})
        entry['turns'] = list(turns)
        entry['updated_at'] = datetime.datetime.now().astimezone().isoformat()

    def delete(self, thread_key):
        self._data.pop(thread_key, None)

    def is_enabled(self, thread_key, default=True):
        return self._data.get(thread_key, {}).get('enabled', default)

    def set_enabled(self, thread_key, value):
        self._data.setdefault(thread_key, {'turns': []})['enabled'] = value

    def list_threads(self):
        return [{'id': key, 'enabled': entry.get('enabled', True), 'turn_count': len(entry.get('turns', [])),
                 'updated_at': entry.get('updated_at')} for key, entry in self._data.items()]

    def clear_all(self):
        self._data.clear()
