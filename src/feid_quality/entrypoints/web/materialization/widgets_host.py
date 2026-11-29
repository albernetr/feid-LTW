"""What the screen `widgets` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/widgets_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class WidgetsHost(Protocol):
    __test__ = False

    ASSERTION_TYPES: Any     # v1 `core.ASSERTION_TYPES`
    JSON_TYPES: Any     # v1 `core.JSON_TYPES`
    parse_value: Any     # v1 `common.parse_value`
    show_value: Any     # v1 `common.show_value`


_host: WidgetsHost | None = None


def set_host(value: WidgetsHost) -> None:
    global _host
    _host = value


def host() -> WidgetsHost:
    if _host is None:
        raise RuntimeError('La pantalla widgets no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
