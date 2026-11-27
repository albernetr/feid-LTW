"""The browser engine: resolves the steps of a UI test (variables, secrets, where it may go) and hands them to a
driver, which carries them out and leaves evidence. Like the HTTP engine, it stores nothing (decision B of E6.3).

A driver fills `record` with the v1 contract every reader already knows: `steps` (one {index, action, passed,
screenshot?} per action), `status` (passed | failed), `error`, and the names of the evidence files it kept
(`screenshot`, `trace`, `video`) inside the evidence folder."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from ..domain.ui import allowed_hosts, ui_base
from ..domain.variables import find_unresolved, substitute

__all__ = ['UiDriver', 'UiPorts', 'UiOutcome', 'run_ui']


class UiDriver(Protocol):
    def run(self, execution_id: str, steps: list[dict], base: str, hosts: set[str], settings: dict,
            environment: dict, record: dict) -> None: ...


@dataclass(frozen=True)
class UiPorts:
    driver_for: Callable[[str | None], UiDriver]        # by the environment's session mode (None, 'live', 'mcp')
    resolve_secret: Callable[[str], str | None]
    validate_steps: Callable[[list], list[str]] = lambda steps: []


@dataclass
class UiOutcome:
    fields: dict
    secrets_used: set = field(default_factory=set)

    @property
    def status(self) -> str:
        return self.fields['status']


def run_ui(execution_id: str, steps: list[dict], environment: dict, settings: dict, ports: UiPorts, *,
           variables: dict | None = None) -> UiOutcome:
    """`settings`: timeout_ms, record_video, record_step_screenshots. Variables: the environment's, then the
    caller's."""
    values = {**(environment.get('variables') or {}), **(variables or {})}
    secrets: set = set()
    record: dict = {'steps': []}
    try:
        resolved = substitute(steps or [], values, secrets, ports.resolve_secret)
        missing = find_unresolved(resolved)
        if missing:
            raise ValueError('Variables sin resolver: ' + ', '.join(missing))
        problems = ports.validate_steps(resolved)
        if problems:
            raise ValueError('; '.join(problems))
        hosts = allowed_hosts(environment)
        mode = environment.get('ui_session_mode') if environment.get('id') else None
        ports.driver_for(mode).run(execution_id, resolved, ui_base(environment), hosts, settings, environment, record)
    except Exception as exc:
        record['status'] = 'failed'
        record['error'] = f'{type(exc).__name__}: {str(exc)}'[:700]
    return UiOutcome(record, secrets)
