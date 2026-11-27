"""Builds a running FEID Quality: database, schema, registry and pipeline."""
from __future__ import annotations

import dataclasses
from pathlib import Path

from sqlalchemy import Engine, MetaData

from feid_quality.capabilities import CapabilityPipeline, CapabilityRegistry
from feid_quality.capabilities import catalog
from feid_quality.platform.config.data_dir import feid_quality_data_dir
from feid_quality.platform.messaging.outbox import EventBus
from feid_quality.platform.persistence.engine import DATABASE_FILE, create_database_engine, sqlite_url
from feid_quality.platform.persistence.migrate import upgrade_to_head
from feid_quality.platform.persistence.schema import METADATA


def schema() -> MetaData:
    """The complete MetaData: importing every table module registers its tables."""
    import feid_quality.capabilities.idempotency  # noqa: F401
    import feid_quality.modules.governance.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.traceability.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.platform.messaging.outbox  # noqa: F401
    return METADATA


@dataclasses.dataclass
class Runtime:
    engine: Engine
    registry: CapabilityRegistry
    pipeline: CapabilityPipeline
    events: EventBus


def default_database_url() -> str:
    folder = feid_quality_data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    return sqlite_url(Path(folder) / DATABASE_FILE)


def build_runtime(database_url: str | None = None, *, migrate: bool | None = None) -> Runtime:
    """`migrate`: defaults to True on SQLite (local, upgraded at startup) and False elsewhere (a shared database
    is only migrated by an explicit command, persistence-model.md section 7)."""
    engine = create_database_engine(database_url or default_database_url())
    metadata = schema()
    if migrate if migrate is not None else engine.dialect.name == 'sqlite':
        upgrade_to_head(engine, metadata)
    registry = CapabilityRegistry(catalog.ALL)
    events = EventBus()
    return Runtime(engine=engine, registry=registry, pipeline=CapabilityPipeline(registry, engine, events=events),
                   events=events)
