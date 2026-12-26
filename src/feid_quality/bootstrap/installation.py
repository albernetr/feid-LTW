"""An installation: its data folder, the database it works on and whoever calls its capabilities."""
from __future__ import annotations

import contextlib
import threading
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

from feid_quality.capabilities import CapabilityError, ErrorCode
from feid_quality.modules.governance import api as governance
from feid_quality.modules.governance.api import Actor, ActorKind

from .actors import AGENT, LOCAL, SCHEDULER
from .runtime import Runtime
from .storage import InstallationStorage
from .throwaway import throwaway_runtime


def caller(runtime: Runtime, actor: Actor) -> Callable[..., dict]:
    """`invoke(capability_id, payload, project_id=)` as that actor; a refusal is a `CapabilityError`."""
    def invoke(capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        key = None if actor.is_human else str(uuid.uuid4())
        return runtime.pipeline.invoke(capability_id, payload, actor=actor, project_id=project_id, idempotency_key=key)
    return invoke


class Installation:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.storage = InstallationStorage(lambda: self.folder)
        self._lock = threading.Lock()
        self._runtime: Runtime | None = None

    @property
    def runtime(self) -> Runtime:
        """On the database that was active when it was first opened."""
        with self._lock:
            if self._runtime is None:
                self._runtime = self.storage.start(self.storage.config.active_backend())
                governance.configure_storage(self.storage)
            return self._runtime

    def close(self) -> None:
        with self._lock:
            if self._runtime is not None:
                self._runtime.engine.dispose()
                self._runtime = None

    def person(self, account_id: str | None) -> Actor:
        """Whoever is signed in; nobody is the local user."""
        if not account_id:
            return LOCAL
        with self.runtime.engine.connect() as connection:
            account = governance.find_account(connection, account_id)
        if account is None:
            raise CapabilityError(ErrorCode.FORBIDDEN, 'Tu cuenta ya no existe en esta instalación: vuelve a entrar')
        return Actor(account.id, ActorKind.HUMAN, account.name)

    def as_(self, actor: Actor) -> Callable[..., dict]:
        """The installation is opened with the first call."""
        return lambda *args, **kwargs: caller(self.runtime, actor)(*args, **kwargs)

    @property
    def local(self) -> Callable[..., dict]:
        return self.as_(LOCAL)

    @property
    def scheduler(self) -> Callable[..., dict]:
        return self.as_(SCHEDULER)

    @property
    def agent(self) -> Callable[..., dict]:
        return self.as_(AGENT)


@contextlib.contextmanager
def throwaway_agent() -> Iterator[Callable[..., dict]]:
    """As the agent, of an installation that leaves no trace."""
    with throwaway_runtime() as runtime:
        yield caller(runtime, AGENT)
