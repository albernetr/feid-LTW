"""What the workbench needs from whoever mounts it (E6.2b-2b): capabilities, the page frame and active project, and
what still lives in the v1 (environments and secrets, so trying a request or a browser test and turning it into a
saved step; the browser recorder; the response tools; the batch and agent panels). Today the host is the v1
(`app/pages/workbench_host.py`).

Trying something (E6.2b-2c, decision B with three levels): a saved test of the project, without unsaved changes, is
run as an execution of that test — it counts for coverage, reports and defects; anything else (a draft, a test with
changes, a history record) is exploration and only enters the person's history."""
from __future__ import annotations

import dataclasses
from typing import Callable, ContextManager, Protocol


@dataclasses.dataclass
class WorkbenchContext:
    """One tab, for the host: its draft (edited in place), its last response, and what the host may do with it.
    Every callable is bound to that tab, so a long task (a conversation being replayed) keeps acting on it even when
    the person moves to another tab."""
    project_id: str | None
    draft: Callable[[], dict]
    result: Callable[[], dict | None]       # the last response in the v1 result shape, or None
    run: Callable[[], dict | None]          # the full run of the last send (not of a response loaded from history)
    load: Callable[[dict], None]            # opens a draft in a new tab (e.g. a case imported from a spec)
    refresh: Callable[[], None]             # redraws the tree (something was saved elsewhere)
    state: Callable[[], dict] = lambda: {}  # the host's own state for the tab (in memory, never remembered)
    mark_saved: Callable[[str, bool], None] = lambda implementation_id, clean: None
    # ^ the tab now shows that saved test (as it is in the database); `clean`: what the tab shows is what was saved
    explore: Callable[[str, dict, dict, dict, str | None], str] = lambda kind, request, response, summary, project_id: ''
    record: Callable[[], str | None] = lambda: None   # the exploration record of the tab's last try, if any
    # ^ records a try that does not count in the person's own history (kind, request, response, summary, project)


@dataclasses.dataclass
class Extension:
    """A panel the host adds: `inspector` (a tab of the right zone), `toolbar` (buttons of the request line) or
    `assistant` (the AI slot of the inspector, reserved for its own stage). `kinds`: the tab kinds it applies to."""
    id: str
    label: str
    icon: str
    render: Callable[[WorkbenchContext], None]
    placement: str = 'inspector'
    kinds: tuple[str, ...] = ('api', 'ui', 'chat')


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

    def send(self, draft: dict, implementation_id: str | None = None, actor_id: str | None = None) -> dict:
        """Sends the draft once. Blocking: call it from `run.io_bound` (so `actor_id`, who runs it, is taken
        before). With `implementation_id` (a saved test,
        unchanged) it is an execution of that test and enters the run history; without it nothing is recorded.
        Answers {run, result, key, resolved_url, project_id, counted}: the full run, its result in the v1 shape, the
        method + absolute URL that identifies the request, and the project its exploration record belongs to."""

    def render_conversation(self, context: WorkbenchContext) -> None:
        """The whole editor of a conversation tab (E6.2b-2d, option B: the v1 conversation, inside the tab). Its
        panels for the inspector come as extensions of kind `chat`; each live turn is exploration."""

    def save_composite(self, project_id: str, draft: dict, saved_id: str | None,
                       expected_updated_at: str | None) -> str:
        """Saves a flow or a suite tab (E6.2b-2e) with the checks of its kind (environments and tests of the
        project, enrichment only from earlier steps…); `saved_id` updates that one. Answers its id. Raises
        ValueError with a message to show (also when someone else changed it meanwhile)."""

    def run_composite(self, kind: str, saved_id: str, cancel, actor_id: str | None = None) -> dict:
        """Runs a saved flow or suite (blocking): it always counts. Answers the run summary (status, case_runs or
        member runs) in the v1 shape."""

    def export_collection(self, collection: dict, fmt: str) -> dict:
        """A collection (or one page: a collection of one item) as a document — `fmt` md, html, pdf or docx —
        with each item's request, note and pinned response: {filename, content_base64}. Blocking (a PDF prints
        with a browser): call it from `run.io_bound`."""

    def collection_brief(self, collection: dict) -> str:
        """The collection as Markdown to hand to another agent."""

    def features(self, project_id: str) -> dict[str, str]:
        """{id: name} of the project's features a flow can validate."""

    def datasets(self, project_id: str) -> list[dict]:
        """[{name, columns, rows}] of the project's datasets a flow can draw rows from."""

    def cancel_token(self):
        """Something with `set()` that asks a running flow or suite to stop after the step in course."""

    def enrich_dialog(self, steps: list[dict], index: int, on_close) -> None:
        """The dialog with the rules that feed a flow step from earlier steps' responses."""

    def run_ui(self, draft: dict, implementation_id: str | None = None, actor_id: str | None = None) -> dict:
        """Runs a browser test's steps once (blocking), like `send`. Answers {run, result: {status, error,
        duration_ms, steps: [{index, action, passed}]}, project_id, counted}."""

    def ui_actions(self) -> dict[str, dict]:
        """{action: {label, needs}} of the browser steps vocabulary."""

    def ui_problems(self, steps: list[dict]) -> list[str]: ...

    def normalize_url(self, raw: str, scheme: str) -> str: ...

    def browse(self, url: str) -> None:
        """Opens a separate browser on the desktop that only looks (blocking until it is closed)."""

    def record(self, url: str) -> dict:
        """Records what the person does in a separate browser (blocking): {steps, unsupported}."""

    def import_codegen(self, script: str) -> dict:
        """The steps of a pasted Playwright Codegen script: {steps, unsupported: [{line, reason}]}."""

    def request_key(self, draft: dict) -> str | None: ...

    def history_project(self, draft: dict) -> str | None:
        """The project a send of this draft is recorded in (its environment's, else the active one), or None."""

    def implementation_parts(self, project_id: str, draft: dict) -> dict:
        """{title, steps: [{kind, technical}], environment_id, settings, attributes?} to save the draft (API, UI or
        conversation) as a standalone implementation; a full URL without environment gets a saved one. Raises
        ValueError with a message to show."""

    def environment_for(self, implementation: dict) -> str:
        """The environment a saved implementation opens with ('' when the person must choose one)."""

    def prefill_draft(self, method: str, path: str, environment_id: str, module_id: str) -> dict:
        """A draft for «Probar» from a contract operation: its query and body sampled from the contract."""

    def prefill_ui_draft(self, name: str, url: str, module_id: str) -> dict:
        """A browser test that starts at a view of a component (its name and route)."""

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
