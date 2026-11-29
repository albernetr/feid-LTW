"""Use cases of secrets: keep one in the credential store and its name in the registry the screens list, forget it,
read it for whoever needs its value (an engine, never a screen)."""
from __future__ import annotations

import datetime as dt
from typing import Protocol

from feid_quality.shared_kernel.errors import InvalidValue

from ..domain.secrets import clean_secret_name


class SecretVault(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...


class SecretRegistry(Protocol):
    """The names of the secrets kept, for listing them (the credential store cannot be listed)."""
    def names(self) -> list[str]: ...

    def save(self, names: list[str], *, by: str, at: dt.datetime) -> None: ...


def names(registry: SecretRegistry) -> list[str]:
    return sorted(registry.names())


def store(vault: SecretVault, registry: SecretRegistry, name: str, value: str, *, by: str, at: dt.datetime) -> str:
    name = clean_secret_name(name)
    if not value:
        raise InvalidValue('El valor del secreto no puede estar vacío')
    vault.set(name, value)
    registry.save(sorted(set(registry.names()) | {name}), by=by, at=at)
    return name


def forget(vault: SecretVault, registry: SecretRegistry, name: str, *, by: str, at: dt.datetime) -> None:
    vault.delete(name)
    known = registry.names()
    if name in known:
        registry.save([n for n in known if n != name], by=by, at=at)


def read(vault: SecretVault, name: str) -> str | None:
    return vault.get(name)
