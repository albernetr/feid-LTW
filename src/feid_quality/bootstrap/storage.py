"""The databases of an installation (CR-26): which one it starts on, and reaching the other one."""
from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from pathlib import Path

from sqlalchemy import URL, Engine, text

from feid_quality.modules.governance import api as governance
from feid_quality.platform.persistence.engine import create_database_engine
from feid_quality.platform.persistence.location import azure_sql_url
from feid_quality.platform.persistence.migrate import DatabaseNotReady, check_ready, prepare
from feid_quality.platform.persistence.mssql_pytds import explain
from feid_quality.platform.persistence.storage_config import SQLITE, AzureSqlConnection, StorageConfig
from feid_quality.shared_kernel.errors import PreconditionFailed

from .runtime import Runtime, build_runtime, default_database_url, schema, seed_reference_data


class InstallationStorage:
    """`folder()`: its data folder, where the local database and the connection to the other one are."""

    def __init__(self, folder: Callable[[], Path]) -> None:
        self._folder = folder
        self.config = StorageConfig(folder, governance.read_secret)

    def url(self, backend: str) -> str | URL:
        if backend == SQLITE:
            return default_database_url(self._folder())
        if self.config.missing():
            raise PreconditionFailed(self.config.missing())
        return azure_sql_url(self.config.connection())

    def start(self, backend: str) -> Runtime:
        """The runtime of the installation on that database; `PreconditionFailed` says why it cannot."""
        url = self.url(backend)
        with _explained():
            return build_runtime(url, data_dir=self._folder())

    def test(self, connection: AzureSqlConnection) -> None:
        with self._engine(connection) as engine, _explained(), engine.connect() as c:
            c.execute(text('SELECT 1'))

    def check(self, connection: AzureSqlConnection) -> None:
        """Reached, and as this version needs it."""
        self.test(connection)
        with self._engine(connection) as engine, _explained():
            check_ready(engine)

    def prepare(self, connection: AzureSqlConnection, *, only_empty: bool) -> bool:
        with self._engine(connection) as engine, _explained():
            try:
                check_ready(engine)
                return False
            except DatabaseNotReady as exc:
                if only_empty and not exc.empty:
                    raise
            changed = prepare(engine, schema())
            seed_reference_data(engine)
            return changed

    @contextlib.contextmanager
    def other(self, backend: str) -> Iterator[Callable[..., dict]]:
        url = self.url(backend)
        with _explained():
            runtime = build_runtime(url)
        try:
            yield runtime.pipeline.invoke
        finally:
            runtime.engine.dispose()

    @contextlib.contextmanager
    def _engine(self, connection: AzureSqlConnection) -> Iterator[Engine]:
        engine = create_database_engine(azure_sql_url(connection))
        try:
            yield engine
        finally:
            engine.dispose()


@contextlib.contextmanager
def _explained() -> Iterator[None]:
    """What the server, the network or the state of the database answered, as a message for the person."""
    try:
        yield
    except DatabaseNotReady as exc:
        raise PreconditionFailed(str(exc)) from exc
    except Exception as exc:
        reason = explain(exc)
        if reason is None:
            raise
        raise PreconditionFailed(reason) from exc

