"""Alembic, driven from code (persistence-model.md section 7): one history in `migrations/`. The caller
(bootstrap) passes the complete `MetaData`, so this package never needs to know which modules exist (R7).

- Local SQLite: `upgrade_to_head` at startup.
- Shared Azure SQL: an explicit command, never at startup, so two clients never migrate the same schema."""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, MetaData, inspect

MIGRATIONS_DIR = Path(__file__).resolve().parent / 'migrations'


def alembic_config(metadata: MetaData | None = None) -> Config:
    config = Config()
    config.set_main_option('script_location', str(MIGRATIONS_DIR).replace('%', '%%'))
    config.attributes['target_metadata'] = metadata
    return config


def upgrade_to_head(engine: Engine, metadata: MetaData | None = None) -> None:
    config = alembic_config(metadata)
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'head')


class DatabaseNotReady(RuntimeError):
    """The database is there but this version cannot work on it as it is."""

    def __init__(self, message: str, *, empty: bool = False) -> None:
        super().__init__(message)
        self.empty = empty


def check_ready(engine: Engine) -> None:
    """A shared database is never migrated on its own (persistence-model.md section 7): it has to be at this version."""
    revision, head = current_revision(engine), head_revision()
    if revision == head:
        return
    if revision is None:
        if inspect(engine).get_table_names():
            raise DatabaseNotReady('Esa base de datos ya tiene tablas que no son de esta aplicación (o son de una versión '
                                   'anterior a la 2.0): usa una base de datos vacía.')
        raise DatabaseNotReady('Esa base de datos está vacía: falta prepararla.', empty=True)
    if revision not in {s.revision for s in ScriptDirectory.from_config(alembic_config()).walk_revisions()}:
        raise DatabaseNotReady('Esa base de datos es de una versión más nueva de la aplicación: actualiza este equipo.')
    raise DatabaseNotReady('Esa base de datos es de una versión anterior: falta prepararla para esta.')


def prepare(engine: Engine, metadata: MetaData) -> bool:
    """Creates or upgrades it, if it can be; whether it had to."""
    try:
        check_ready(engine)
        return False
    except DatabaseNotReady as exc:
        revision = current_revision(engine)
        known = revision is not None and revision in {s.revision for s in ScriptDirectory.from_config(alembic_config())
                                                      .walk_revisions()}
        if not exc.empty and not known:
            raise
    upgrade_to_head(engine, metadata)
    return True


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()
