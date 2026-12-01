"""Where secrets live: the operating system credential store (with an environment variable of the same name as
fallback, platform/secrets) and, for their names, the installation setting `secret_names`."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from feid_quality.platform.secrets.store import DEFAULT_SERVICE, SecretStore
from feid_quality.shared_kernel.errors import PreconditionFailed

from .persistence.setting_repository import SqlSettings

REGISTRY_SETTING = 'secret_names'


class KeyringVault:
    def __init__(self, service: str = DEFAULT_SERVICE) -> None:
        self._store = SecretStore(service)

    def get(self, name: str) -> str | None:
        return self._store.get(name)

    def set(self, name: str, value: str) -> None:
        try:
            self._store.set(name, value)
        except Exception as exc:   # whatever the system's store answers (locked, too long a value…): never the value
            raise PreconditionFailed('El almacén de credenciales del sistema no guardó el secreto '
                                     f'({type(exc).__name__}): está bloqueado o el valor es demasiado largo.') from exc

    def delete(self, name: str) -> None:
        self._store.delete(name)


class SettingSecretRegistry:
    def __init__(self, connection: Connection) -> None:
        self._settings = SqlSettings(connection)

    def names(self) -> list[str]:
        return list(self._settings.get(REGISTRY_SETTING) or [])

    def save(self, names: list[str], *, by: str, at: dt.datetime) -> None:
        self._settings.put(REGISTRY_SETTING, list(names), by=by, at=at)
