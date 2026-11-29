"""What the screen `storage` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/storage_settings_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class StorageHost(Protocol):
    __test__ = False

    AzureSqlConfigError: Any     # v1 `azure_sql_backend.AzureSqlConfigError`
    _config: Any     # v1 `azure_sql_backend._config`
    active_backend: Any     # v1 `assistant_memory_config.active_backend`
    azure_sql_connection_config: Any     # v1 `storage_config.azure_sql_connection_config`
    confirm_with_phrase: Any     # v1 `common.confirm_with_phrase`
    describe_error: Any     # v1 `azure_sql_backend.describe_error`
    evidence_folder: Any     # v1 `core.evidence_folder`
    frame: Any     # v1 `common.frame`
    get_adapter: Any     # v1 `assistant_memory.get_adapter`
    preview_sync: Any     # v1 `storage_sync.preview_sync`
    set_active: Any     # v1 `assistant_memory_config.set_active`
    set_azure_sql: Any     # v1 `storage_config.set_azure_sql`
    set_evidence_folder: Any     # v1 `core.set_evidence_folder`
    sync: Any     # v1 `storage_sync.sync`
    team_config_card: Any     # v1 `common.team_config_card`
    test_connection: Any     # v1 `azure_sql_backend.test_connection`


_host: StorageHost | None = None


def set_host(value: StorageHost) -> None:
    global _host
    _host = value


def host() -> StorageHost:
    if _host is None:
        raise RuntimeError('La pantalla storage no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
