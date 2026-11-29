"""What the screen `login` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/login_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class LoginHost(Protocol):
    __test__ = False

    authenticate_password: Any     # v1 `core.authenticate_password`
    create_user: Any     # v1 `core.create_user`
    current_user: Any     # v1 `common.current_user`
    get_user_by_windows_username: Any     # v1 `core.get_user_by_windows_username`
    list_items: Any     # v1 `core.list_items`
    login: Any     # v1 `common.login`


_host: LoginHost | None = None


def set_host(value: LoginHost) -> None:
    global _host
    _host = value


def host() -> LoginHost:
    if _host is None:
        raise RuntimeError('La pantalla login no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
