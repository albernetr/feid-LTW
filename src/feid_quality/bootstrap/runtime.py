"""Builds a running FEID Quality: database, schema, registry and pipeline."""
from __future__ import annotations

import dataclasses
from pathlib import Path

from sqlalchemy import Engine, MetaData

from feid_quality.capabilities import CapabilityPipeline, CapabilityRegistry
from feid_quality.capabilities import catalog
from feid_quality.modules.execution import api as execution
from feid_quality.modules.governance import api as governance
from feid_quality.platform.config.data_dir import feid_quality_data_dir
from feid_quality.platform.files import evidence_folder
from feid_quality.platform.messaging.outbox import EventBus
from feid_quality.platform.persistence.engine import create_database_engine
from feid_quality.platform.persistence.location import database_url
from feid_quality.platform.persistence.migrate import upgrade_to_head
from feid_quality.platform.persistence.schema import METADATA
from feid_quality.platform.persistence.storage_config import SQLITE

EVIDENCE = 'evidence'   # inside the data folder


def schema() -> MetaData:
    """The complete MetaData: importing every table module registers its tables."""
    import feid_quality.capabilities.idempotency  # noqa: F401
    import feid_quality.modules.governance.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.projects.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.representation.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.requirements.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.test_design.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.materialization.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.execution.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.traceability.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.exploration.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.defects.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.modules.test_items.infrastructure.persistence.tables  # noqa: F401
    import feid_quality.platform.messaging.outbox  # noqa: F401
    return METADATA


@dataclasses.dataclass
class Runtime:
    engine: Engine
    registry: CapabilityRegistry
    pipeline: CapabilityPipeline
    events: EventBus


def default_database_url(folder: Path | None = None, backend: str = SQLITE) -> str:
    """While the v1 coexists it passes its own data folder and backend, so the new database sits next to the v1
    one (E4.0); on its own, FEID Quality uses its data folder."""
    folder = Path(folder) if folder is not None else feid_quality_data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    return database_url(folder, backend)


def seed_reference_data(engine: Engine) -> None:
    """Data every installation needs and the code defines (built-in schemas). Idempotent; runs right after the
    schema upgrade, so a shared database gets it with its explicit migration command too."""
    from feid_quality.modules.representation import api as representation
    with engine.begin() as connection:
        representation.ensure_builtin_schemas(connection)
        representation.ensure_builtin_documents(connection)


def _forget_files(folder: Path, keep_evidence: bool) -> None:
    """What an installation that starts from zero leaves outside the database."""
    governance.assistant_memory.clear_all()
    if not keep_evidence:
        evidence_folder.clear(folder / EVIDENCE)


def build_runtime(database_url: str | None = None, *, migrate: bool | None = None,
                  data_dir: Path | None = None) -> Runtime:
    """`migrate`: defaults to True on SQLite (local, upgraded at startup) and False elsewhere (a shared database
    is only migrated by an explicit command, persistence-model.md section 7). `data_dir`: the installation's folder
    of local files — the evidence of executions (`evidence/`, removed once their rows are gone), the scheduler's
    lock and the live browser profiles."""
    engine = create_database_engine(database_url or default_database_url())
    metadata = schema()
    if migrate if migrate is not None else engine.dialect.name == 'sqlite':
        upgrade_to_head(engine, metadata)
        seed_reference_data(engine)
    registry = CapabilityRegistry(catalog.ALL)
    events = EventBus()
    if data_dir is not None:
        folder = Path(data_dir)
        execution.configure_data_folder(lambda: folder)
        governance.configure_data_folder(lambda: folder)
        events.subscribe('execution.evidence_discarded',
                         lambda event: evidence_folder.discard(folder / EVIDENCE, event['payload']['storage_paths']))
        events.subscribe('workspace.reset', lambda event: _forget_files(folder, event['payload']['keep_evidence']))
    return Runtime(engine=engine, registry=registry, pipeline=CapabilityPipeline(registry, engine, events=events),
                   events=events)
