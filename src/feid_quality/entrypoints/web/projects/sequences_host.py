"""What the screen `sequences` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/sequences_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class SequencesHost(Protocol):
    __test__ = False

    DYNAMIC_VAR_HINTS: Any     # v1 `widgets.DYNAMIC_VAR_HINTS`
    current_sequence: Any     # v1 `core.current_sequence`
    delete: Any     # v1 `core.delete`
    frame: Any     # v1 `common.frame`
    list_named_sequences: Any     # v1 `core.list_named_sequences`
    reset_named_sequence: Any     # v1 `core.reset_named_sequence`
    set_sequence: Any     # v1 `core.set_sequence`


_host: SequencesHost | None = None


def set_host(value: SequencesHost) -> None:
    global _host
    _host = value


def host() -> SequencesHost:
    if _host is None:
        raise RuntimeError('La pantalla sequences no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
