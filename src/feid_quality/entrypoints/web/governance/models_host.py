"""What the screen `models` needs from whoever mounts it: until each piece moves, the v1 names it
still uses — this Protocol is their exact inventory. Today the host is the v1 (`app/pages/llm_models_host.py`)."""
from __future__ import annotations

from typing import Any, Protocol


class ModelsHost(Protocol):
    __test__ = False

    AUTH_STYLES: Any     # v1 `llm.AUTH_STYLES`
    LLMError: Any     # v1 `llm.LLMError`
    PRESETS: Any     # v1 `llm.PRESETS`
    PROFILE_FIELDS: Any     # v1 `llm.PROFILE_FIELDS`
    PROTOCOLS: Any     # v1 `llm.PROTOCOLS`
    activate_profile: Any     # v1 `llm.activate_profile`
    active_profile_id: Any     # v1 `llm.active_profile_id`
    delete_profile: Any     # v1 `llm.delete_profile`
    frame: Any     # v1 `common.frame`
    get_profile: Any     # v1 `llm.get_profile`
    is_local: Any     # v1 `llm.is_local`
    list_profiles: Any     # v1 `llm.list_profiles`
    profile_secret_name: Any     # v1 `llm.profile_secret_name`
    save_profile: Any     # v1 `llm.save_profile`
    secret_get: Any     # v1 `core.secret_get`
    team_config_card: Any     # v1 `common.team_config_card`
    test_connection: Any     # v1 `llm.test_connection`


_host: ModelsHost | None = None


def set_host(value: ModelsHost) -> None:
    global _host
    _host = value


def host() -> ModelsHost:
    if _host is None:
        raise RuntimeError('La pantalla models no tiene anfitrión: móntala desde quien la aloja (hoy, la v1)')
    return _host
