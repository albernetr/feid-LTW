"""What Ambientes needs from whoever mounts it (CR-7): the page frame and, until each piece moves, the v1
engines it still calls — this Protocol is their exact inventory. Today the host is the v1
(`app/pages/environments_host.py`); a method disappears from here when its engine moves to a capability."""
from __future__ import annotations

from typing import Any, ContextManager, Protocol


class EnvironmentsHost(Protocol):
    __test__ = False

    DEFAULT_LIVE_PORT: Any                     # from the v1 `recorder`
    DEFAULT_MCP_PORT: Any                     # from the v1 `mcp_bridge`

    def capture_session(self, *args, **kwargs) -> Any: ...     # v1 `recorder`
    def clear_ui_session(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def close_live_browser(self, *args, **kwargs) -> Any: ...     # v1 `recorder`
    def close_mcp_bridge(self, *args, **kwargs) -> Any: ...     # v1 `mcp_bridge`
    def delete(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def delete_live_profile(self, *args, **kwargs) -> Any: ...     # v1 `recorder`
    def environment_flags(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def environment_kind_label(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def fmt_time(self, *args, **kwargs) -> Any: ...     # v1 `common`
    def frame(self, title: str, route: str, **options) -> ContextManager: ...
    def get(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def get_active_project_id(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def launch_live_browser(self, *args, **kwargs) -> Any: ...     # v1 `recorder`
    def launch_mcp_bridge(self, *args, **kwargs) -> Any: ...     # v1 `mcp_bridge`
    def list_items(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def list_project_items(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def live_browser_running(self, *args, **kwargs) -> Any: ...     # v1 `recorder`
    def mcp_server_running(self, *args, **kwargs) -> Any: ...     # v1 `mcp_bridge`
    def refresh_token(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def require_project(self, *args, **kwargs) -> Any: ...     # v1 `common`
    def save(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def save_ui_session(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def secret_delete(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def secret_names(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def secret_set(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def suite_steps(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def ui_session_secret_name(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def validate_base_url(self, *args, **kwargs) -> Any: ...     # v1 `core`
    def validate_hostname(self, *args, **kwargs) -> Any: ...     # v1 `core`


_host: EnvironmentsHost | None = None


def set_host(value: EnvironmentsHost) -> None:
    global _host
    _host = value


def host() -> EnvironmentsHost:
    if _host is None:
        raise RuntimeError('Ambientes: la pantalla no tiene anfitrión; móntala desde quien la aloja (hoy, la v1)')
    return _host
