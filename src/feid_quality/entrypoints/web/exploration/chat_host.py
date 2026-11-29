"""What the screen `chat` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/chat_page_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class ChatHost(Protocol):
    __test__ = False

    LLMError: Any     # v1 `llm.LLMError`
    assistant_reply: Any     # v1 `llm.assistant_reply`
    get_adapter: Any     # v1 `assistant_memory.get_adapter`
    judge_conversation: Any     # v1 `llm.judge_conversation`
    status: Any     # v1 `llm.status`
    suggest_next_turn: Any     # v1 `llm.suggest_next_turn`


_host: ChatHost | None = None


def set_host(value: ChatHost) -> None:
    global _host
    _host = value


def host() -> ChatHost:
    if _host is None:
        raise RuntimeError('La pantalla chat no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
