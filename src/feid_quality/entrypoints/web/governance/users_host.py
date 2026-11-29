"""What the screen `users` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/users_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class UsersHost(Protocol):
    __test__ = False

    current_user_id: Any     # v1 `common.current_user_id`
    delete_user: Any     # v1 `core.delete_user`
    frame: Any     # v1 `common.frame`
    list_items: Any     # v1 `core.list_items`


_host: UsersHost | None = None


def set_host(value: UsersHost) -> None:
    global _host
    _host = value


def host() -> UsersHost:
    if _host is None:
        raise RuntimeError('La pantalla users no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
