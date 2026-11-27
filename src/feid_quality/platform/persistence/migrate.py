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
from sqlalchemy import Engine, MetaData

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


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()
