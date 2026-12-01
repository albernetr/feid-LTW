"""Where the installation keeps its data (CR-26): a file of its own or the Azure SQL database a team shares. The one in
use changes on the next start, never while running."""
from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Any, Callable, Protocol

Invoke = Callable[..., dict]     # a capability of the other database: (capability_id, payload, actor=)


class Storage(Protocol):
    config: Any                  # platform.persistence.storage_config.StorageConfig

    def test(self, connection) -> None:
        """Whether it can be reached and signed in to; `InvalidValue` says why not."""

    def prepare(self, connection, *, only_empty: bool) -> bool:
        """Leaves that database as this version needs it; whether it had to. `only_empty`: one that has data must
        already be so."""

    def other(self, backend: str) -> AbstractContextManager[Invoke]:
        """The capabilities of the database that is not in use."""
