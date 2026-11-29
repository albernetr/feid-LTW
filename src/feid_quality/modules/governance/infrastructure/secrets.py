"""Where secrets live: the operating system credential store (with an environment variable of the same name as
fallback, platform/secrets) and, for their names, the installation setting `secret_names`."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from feid_quality.platform.secrets.store import DEFAULT_SERVICE, SecretStore
from feid_quality.shared_kernel import records as shared_records

from ..domain.records import Setting
from .persistence import record_repositories

REGISTRY_SETTING = 'secret_names'


class KeyringVault:
    def __init__(self, service: str = DEFAULT_SERVICE) -> None:
        self._store = SecretStore(service)

    def get(self, name: str) -> str | None:
        return self._store.get(name)

    def set(self, name: str, value: str) -> None:
        self._store.set(name, value)

    def delete(self, name: str) -> None:
        self._store.delete(name)


class SettingSecretRegistry:
    def __init__(self, connection: Connection) -> None:
        self._repo = record_repositories.settings(connection)

    def names(self) -> list[str]:
        setting = self._repo.get(REGISTRY_SETTING)
        return list((setting.attributes.get('value') if setting else None) or [])

    def save(self, names: list[str], *, by: str, at: dt.datetime) -> None:
        attributes = {'value': list(names)}
        if self._repo.get(REGISTRY_SETTING) is None:
            shared_records.create(self._repo, Setting, id=REGISTRY_SETTING, attributes=attributes, by=by, at=at)
        else:
            shared_records.change(self._repo, REGISTRY_SETTING, attributes=attributes, by=by, at=at)
