"""Assistant types. A turn is `{'who': 'user'|'assistant', 'text': str}`; a thread is the list of the turns of one
conversation, and its `AssistantMemory` is where the host page keeps it."""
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


class AssistantMemory(abc.ABC):
    """Where one conversation is kept."""

    @abc.abstractmethod
    def load(self) -> list:
        """Its turns, in order."""

    @abc.abstractmethod
    def append(self, turn: dict) -> None:
        """One more turn; nothing is kept while it does not remember."""

    @abc.abstractmethod
    def trim(self, keep_last: int) -> None:
        """Only the last ones stay (0: none)."""

    @abc.abstractmethod
    def remembers(self) -> bool:
        ...

    @abc.abstractmethod
    def remember(self, value: bool, turns: list) -> None:
        """Whether it keeps new turns; when it starts to, with what was said so far (`turns`)."""


class PageMemory(AssistantMemory):
    """Lasts as long as the page: for what is not saved yet, and for demos."""

    def __init__(self, remembers: bool = True) -> None:
        self._remembers, self._turns = remembers, []

    def load(self) -> list:
        return list(self._turns)

    def append(self, turn: dict) -> None:
        if self._remembers:
            self._turns.append(turn)

    def trim(self, keep_last: int) -> None:
        self._turns = self._turns[-keep_last:] if keep_last else []

    def remembers(self) -> bool:
        return self._remembers

    def remember(self, value: bool, turns: list) -> None:
        self._remembers = value
        if value:
            self._turns = list(turns)
