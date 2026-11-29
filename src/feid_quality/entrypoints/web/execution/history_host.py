"""What the screen `history` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/runs_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class HistoryHost(Protocol):
    __test__ = False

    STATUS_LABEL: Any     # v1 `common.STATUS_LABEL`
    fmt_time: Any     # v1 `common.fmt_time`
    frame: Any     # v1 `common.frame`
    get: Any     # v1 `core.get`
    get_active_project_id: Any     # v1 `core.get_active_project_id`
    list_items: Any     # v1 `core.list_items`
    purge_evidence: Any     # v1 `core.purge_evidence`
    show_run: Any     # v1 `common.show_run`
    user_display_name: Any     # v1 `core.user_display_name`


_host: HistoryHost | None = None


def set_host(value: HistoryHost) -> None:
    global _host
    _host = value


def host() -> HistoryHost:
    if _host is None:
        raise RuntimeError('La pantalla history no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
