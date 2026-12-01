"""Bridge from the v1 to LTW 2.0 (ADR-0004, M3): the v1 uses the new runtime, never the other way round.

- One runtime per data folder, on the backend chosen for it (persistence-model.md section 8).
- Writes go through capabilities (actor, policy, versions, audit). Reads go through module facades, like any
  module reading another one, so a page render does not write audit rows.
- The first time a data folder is opened, the contexts already moved are migrated once from the v1 tables
  (migration-strategy.md section 2). The record of what was migrated lives next to the database, so a team sharing
  a folder migrates it once.

Everything here disappears with `app/`."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import uuid

from feid_quality.bootstrap.runtime import Runtime
from feid_quality.bootstrap.storage import InstallationStorage
from feid_quality.bootstrap.throwaway import throwaway_runtime
from feid_quality.capabilities import CapabilityError
from feid_quality.modules.governance import api as governance
from feid_quality.platform.persistence.storage_config import AZURE_SQL
from feid_quality.modules.governance.api import Actor, ActorKind, AutonomyLevel

from . import core

LEDGER_FILE = 'feid_quality_migrations.json'
# Calls made without a logged-in person (CLI, scheduler, tests) act as the person running this installation.
LOCAL_ACTOR = Actor('v1-local', ActorKind.HUMAN, 'Usuario local (v1)')
# What runs a flow on its own: the scheduler and an agent through the CLI or the local API. They may only run.
_RUNS = frozenset({'execution.runs.start', 'execution.runs.advance', 'execution.runs.cancel'})
SCHEDULER_ACTOR = Actor('scheduler', ActorKind.AUTOMATION, 'Programación automática', AutonomyLevel.ACT_REVERSIBLE,
                        _RUNS | {'execution.scheduler.take', 'execution.scheduler.report'})
# What the protocol needs: nothing of people, secrets, connections or approvals, and what a person approved is not changed.
AGENT_ACTOR = Actor('agent', ActorKind.AGENT, 'Agente (CLI / API)', AutonomyLevel.ACT_WITH_APPROVAL, _RUNS | {
    'projects.list', 'projects.create', 'agents.specs.schema', 'agents.specs.validate', 'agents.specs.digest', 'agents.specs.import',
    'agents.bundle.schema', 'agents.bundle.validate', 'agents.bundle.import', 'agents.bundle.export', 'agents.token.check',
    'execution.tests.run', 'execution.records.get', 'execution.failure.get'})

_lock = threading.RLock()
_runtimes: dict[str, Runtime] = {}


def storage() -> InstallationStorage:
    return InstallationStorage(lambda: core.ROOT)


def runtime() -> Runtime:
    """The one of the data folder, on the database that was active when it was first opened."""
    with _lock:
        current = _runtimes.get(str(core.ROOT))
        if current is None:
            found = storage()
            backend = found.config.active_backend()
            current = found.start(backend)
            governance.configure_storage(found)
            _runtimes[str(core.ROOT)] = current
            if backend != AZURE_SQL:     # what the v1 left is in the local folder: it is brought to the local database
                current.events.subscribe('workspace.reset', lambda event, root=core.ROOT: _forget_the_v1(root))
                _migrate_once(current)
        return current


@contextlib.contextmanager
def reading():
    """A read-only connection to the new database."""
    with runtime().engine.connect() as connection:
        yield connection


def current_actor() -> Actor:
    try:
        from nicegui import app
        user_id = app.storage.user.get('user_id')
    except Exception:
        user_id = None
    if not user_id:
        return LOCAL_ACTOR
    with reading() as connection:
        account = governance.find_account(connection, user_id)
    if account is None:
        raise ValueError('Tu cuenta ya no existe en esta instalación: vuelve a entrar')
    return Actor(account.id, ActorKind.HUMAN, account.name)


def invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None,
           actor: Actor | None = None, idempotency_key: str | None = None) -> dict:
    """Runs a capability; its error becomes the ValueError the v1 screens already show."""
    actor = actor or current_actor()
    if not actor.is_human and not idempotency_key:
        idempotency_key = str(uuid.uuid4())
    try:
        return runtime().pipeline.invoke(capability_id, payload, actor=actor, project_id=project_id,
                                         idempotency_key=idempotency_key)
    except CapabilityError as exc:
        raise ValueError(exc.message) from exc


def scheduler_invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
    return invoke(capability_id, payload, project_id=project_id, actor=SCHEDULER_ACTOR)


def agent_invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
    """As the agent; a refusal stays a `CapabilityError`, with the path of each error."""
    return runtime().pipeline.invoke(capability_id, payload, actor=AGENT_ACTOR, project_id=project_id,
                                     idempotency_key=str(uuid.uuid4()))


@contextlib.contextmanager
def throwaway_agent():
    """`agent_invoke` of an installation that leaves no trace."""
    with throwaway_runtime() as current:
        yield lambda capability_id, payload=None, *, project_id=None: current.pipeline.invoke(
            capability_id, payload, actor=AGENT_ACTOR, project_id=project_id, idempotency_key=str(uuid.uuid4()))


def background_invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None):
    """A capability to run in a thread: the person is taken now (a thread has no browser session)."""
    actor = current_actor()
    return lambda later=None: invoke(capability_id, payload if later is None else later, project_id=project_id, actor=actor)


# --------------------------------------------------------------------------- one-time migration

def _ledger_path():
    return core.ROOT / LEDGER_FILE


def ledger() -> dict:
    path = _ledger_path()
    try:
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except (ValueError, OSError):
        return {}


def _forget_the_v1(root) -> None:
    """The workspace starts from zero: nothing is left of what was migrated, and nothing is migrated again."""
    path = root / LEDGER_FILE
    if path.is_file():
        path.write_text(json.dumps({context: {} for context in json.loads(path.read_text(encoding='utf-8'))}, indent=2),
                        encoding='utf-8')
    old = root / core.DB.name
    if old.is_file():
        with contextlib.closing(sqlite3.connect(old, timeout=30)) as con:
            for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                con.execute(f'DELETE FROM "{table}"')
            con.commit()
            con.execute('VACUUM')


def _migrate_once(current: Runtime) -> None:
    from . import v2_migration
    done = ledger()
    for context, migrate in v2_migration.CONTEXTS:
        if context in done:
            continue
        report = migrate(current, apply=True, previous=done)
        done[context] = report
        core.ROOT.mkdir(parents=True, exist_ok=True)
        _ledger_path().write_text(json.dumps(done, indent=2, ensure_ascii=False), encoding='utf-8')
