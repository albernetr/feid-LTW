"""Engine creation. SQLite gets the pragmas of persistence-model.md section 2 on every connection."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import URL, Connection, Engine, Select, Table, create_engine, event, make_url
from sqlalchemy.pool import StaticPool

DATABASE_FILE = 'feid_quality.sqlite3'
POOL_RECYCLE_S = 300


def sqlite_url(path: Path) -> str:
    return f'sqlite:///{Path(path).as_posix()}'


def memory_url() -> str:
    """In-memory SQLite shared by every connection of the engine (tests, previews)."""
    return 'sqlite://'


def create_database_engine(url: str | URL, *, echo: bool = False) -> Engine:
    kwargs: dict = {'echo': echo}
    if make_url(url).get_backend_name() == 'mssql':     # idle connections are closed by the server
        kwargs.update(pool_pre_ping=True, pool_recycle=POOL_RECYCLE_S)
    if url == memory_url():
        kwargs.update(poolclass=StaticPool, connect_args={'check_same_thread': False})
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == 'sqlite':
        from feid_quality.platform.persistence.location import journal_mode
        database = engine.url.database
        mode = journal_mode(database) if database else 'WAL'   # WAL is unsafe on a shared network folder
        event.listen(engine, 'connect', lambda connection, _record: _sqlite_pragmas(connection, mode))
    return engine


def to_change(query: Select, table: Table) -> Select:
    """What is read to be changed at once in the same transaction: on a shared database nobody else reads it to change
    it meanwhile (SQLite has one writer at a time)."""
    return query.with_hint(table, 'WITH (UPDLOCK, HOLDLOCK)', 'mssql')


@contextmanager
def short_transaction(connection: Connection) -> Iterator[Connection]:
    """A transaction of its own, committed at once, for a write whose lock must not last as long as the unit of work
    of `connection` (which may be about to wait for another system). When that unit of work already wrote on SQLite
    —one writer at a time— or the database is the in-memory one —a single connection—, it is `connection` itself."""
    engine = connection.engine
    if engine.dialect.name == 'sqlite' and (isinstance(engine.pool, StaticPool)
                                            or connection.connection.dbapi_connection.in_transaction):
        yield connection
        return
    with engine.begin() as own:
        yield own


def _sqlite_pragmas(dbapi_connection, journal: str) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute('PRAGMA foreign_keys = ON')
        cursor.execute(f'PRAGMA journal_mode = {journal}')
        cursor.execute('PRAGMA busy_timeout = 5000')
    finally:
        cursor.close()
