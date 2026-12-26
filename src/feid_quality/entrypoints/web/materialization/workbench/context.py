"""What the editors and panels of the workbench get of one tab (E6.2b-2b).

Trying something (E6.2b-2c, decision B with three levels): a saved test of the project, without unsaved changes, is
run as an execution of that test — it counts for coverage, reports and defects; anything else (a draft, a test with
changes, a history record) is exploration and only enters the person's history."""
from __future__ import annotations

import dataclasses
from typing import Callable


@dataclasses.dataclass
class WorkbenchContext:
    """One tab, for its editors and panels: its draft (edited in place), its last response, and what may be done with it.
    Every callable is bound to that tab, so a long task (a conversation being replayed) keeps acting on it even when
    the person moves to another tab."""
    project_id: str | None
    draft: Callable[[], dict]
    result: Callable[[], dict | None]       # the last response as the response zone draws it, or None
    run: Callable[[], dict | None]          # the execution of the last send (not of a response loaded from history)
    load: Callable[[dict], None]            # opens a draft in a new tab (e.g. a case imported from a spec)
    refresh: Callable[[], None]             # redraws the tree (something was saved elsewhere)
    state: Callable[[], dict] = lambda: {}  # what an editor keeps for the tab (in memory, never remembered)
    counted: Callable[[], bool] = lambda: False   # whether that execution counted (it is in the run history)
    mark_saved: Callable[[str, bool], None] = lambda implementation_id, clean: None
    # ^ the tab now shows that saved test (as it is in the database); `clean`: what the tab shows is what was saved
    explore: Callable[[str, dict, dict, dict, str | None], str] = lambda kind, request, response, summary, project_id: ''
    record: Callable[[], str | None] = lambda: None   # the exploration record of the tab's last try, if any
    open_saved: Callable[[str, bool], None] = lambda implementation_id, resume: None
    toolbar: object = None                  # the element where the editor draws its actions, beside the tabs
    # ^ opens a saved conversation in its tab (resume=False: with a blank conversation, as a template starts one)
    # ^ records a try that does not count in the person's own history (kind, request, response, summary, project)


@dataclasses.dataclass
class Extension:
    """A panel of the inspector: `inspector` (a tab of the right zone), `toolbar` (buttons of the request line) or
    `assistant` (the AI slot of the inspector, reserved for its own stage). `kinds`: the tab kinds it applies to."""
    id: str
    label: str
    icon: str
    render: Callable[[WorkbenchContext], None]
    placement: str = 'inspector'
    kinds: tuple[str, ...] = ('api', 'ui', 'chat')
