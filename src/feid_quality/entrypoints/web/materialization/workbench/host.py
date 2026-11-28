"""What the workbench needs from whoever mounts it (E6.2b-2b): capabilities, the page frame and active project, and
what still lives in the v1 (environments and secrets, so sending a request and turning it into a saved step; the
response tools; the batch and agent panels). Today the host is the v1 (`app/pages/workbench_host.py`)."""
from __future__ import annotations

import dataclasses
from typing import Callable, ContextManager, Protocol


@dataclasses.dataclass
class WorkbenchContext:
    """The open tab, for an extension: its draft (edited in place), its last response and how to redraw."""
    project_id: str | None
    draft: Callable[[], dict]
    result: Callable[[], dict | None]       # the last response in the v1 result shape, or None
    run: Callable[[], dict | None]          # the full run of the last send (not of a response loaded from history)
    load: Callable[[dict], None]            # replaces the open tab's draft (e.g. a case imported from a spec)
    refresh: Callable[[], None]             # redraws the tree (something was saved elsewhere)


@dataclasses.dataclass
class Extension:
    """A panel the host adds: `inspector` (a tab of the right zone) or `toolbar` (buttons of the request line)."""
    id: str
    label: str
    icon: str
    render: Callable[[WorkbenchContext], None]
    placement: str = 'inspector'


class WorkbenchHost(Protocol):
    __test__ = False

    def invoke(self, capability_id: str, payload: dict | None = None, *, project_id: str | None = None) -> dict:
        """Runs a capability as the person using the screen; raises ValueError with a message to show."""

    def active_project_id(self) -> str | None: ...

    def actor_id(self) -> str: ...

    def frame(self, title: str, route: str, **options) -> ContextManager: ...

    def projects(self) -> dict[str, str]:
        """{id: name} of the projects the person sees."""

    def environments(self) -> list[dict]:
        """[{id, name, project_id, base_url}] a request can be sent against."""

    def modules(self, project_id: str) -> dict[str, str]:
        """{id: name} of the project's components (the tree groups saved items by them)."""

    def placeholders(self, draft: dict) -> tuple[list[str], list[str]]:
        """({{variables}} with a value, the ones without) used by the draft."""

    def send(self, draft: dict) -> dict:
        """Sends the draft once (nothing enters the run history). Blocking: call it from `run.io_bound`.
        Answers {run, result, key, resolved_url, project_id}: the full run, its result in the v1 shape, the
        method + absolute URL that identifies the request, and the project its exploration record belongs to."""

    def request_key(self, draft: dict) -> str | None: ...

    def history_project(self, draft: dict) -> str | None:
        """The project a send of this draft is recorded in (its environment's, else the active one), or None."""

    def implementation_parts(self, project_id: str, draft: dict) -> dict:
        """{title, steps: [{kind, technical}], environment_id} to save the draft as a standalone implementation;
        a full URL without environment gets a saved one. Raises ValueError with a message to show."""

    def environment_for(self, implementation: dict) -> str:
        """The environment a saved implementation opens with ('' when the person must choose one)."""

    def prefill_draft(self, method: str, path: str, environment_id: str, module_id: str) -> dict:
        """A draft for «Probar» from a contract operation: its query and body sampled from the contract."""

    def connectivity(self, draft: dict) -> dict:
        """{ok, url, steps: [{name, ok, ms, detail}]} for the draft's target (blocking)."""

    def curl(self, draft: dict) -> str: ...

    def snapshot_assertions(self, http_status: int, body: str, mode: str, ignore: list[str]) -> list[dict]: ...

    def json_paths(self, body: str) -> list:
        """[(path, preview)] of a JSON body, for picking a JSONPath."""

    def volatile_paths(self, body: str) -> list[str]: ...

    def diff(self, previous_body: str, body: str) -> list[str]: ...

    def describe_rule(self, rule: dict) -> str: ...

    def show_run(self, run: dict) -> None: ...

    def render_assertions(self, get_rules: Callable[[], list], get_results: Callable[[], list],
                          get_paths: Callable[[], list]) -> Callable:
        """The assertions editor (with the last result next to each rule); answers its refresh."""

    def extensions(self) -> list[Extension]: ...


_host: WorkbenchHost | None = None


def set_host(value: WorkbenchHost) -> None:
    global _host
    _host = value


def host() -> WorkbenchHost:
    if _host is None:
        raise RuntimeError('El banco de trabajo no tiene host: móntalo desde quien lo aloja (hoy, la v1)')
    return _host
