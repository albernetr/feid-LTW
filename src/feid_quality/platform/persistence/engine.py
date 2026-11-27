"""Engine creation. SQLite gets the pragmas of persistence-model.md section 2 on every connection."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import StaticPool

DATABASE_FILE = 'feid_quality.sqlite3'


def sqlite_url(path: Path) -> str:
    return f'sqlite:///{Path(path).as_posix()}'


def memory_url() -> str:
    """In-memory SQLite shared by every connection of the engine (tests, previews)."""
    return 'sqlite://'


def create_database_engine(url: str, *, echo: bool = False) -> Engine:
    kwargs: dict = {'echo': echo}
    if url == memory_url():
        kwargs.update(poolclass=StaticPool, connect_args={'check_same_thread': False})
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == 'sqlite':
        event.listen(engine, 'connect', _sqlite_pragmas)
    return engine


def _sqlite_pragmas(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute('PRAGMA foreign_keys = ON')
        cursor.execute('PRAGMA journal_mode = WAL')
        cursor.execute('PRAGMA busy_timeout = 5000')
    finally:
        cursor.close()
