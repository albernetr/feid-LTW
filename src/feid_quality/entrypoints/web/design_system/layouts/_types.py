"""Types shared by the layouts."""
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class Panel:
    """A panel `workspace_layout` can show: in the side rail (when given in `side_panels`) or as an anchor that
    is always available in the center (when given in `center_anchors`).

    `render` may be called MORE THAN ONCE ON THE SAME PAGE (once in the side panel, again if a copy is dragged
    to the center): it must be safe to call twice and read/write the same external state as the other
    instance, never assume it is the only mounted instance.

    `on_remove` runs AFTER `workspace_layout` took the panel out of the center (closed with its "x"), so the
    host page can sync its own state if needed."""
    key: str
    label: str
    icon: str
    render: Callable[[], None]
    draggable: bool = True
    on_remove: Optional[Callable[[], None]] = None


@dataclass(frozen=True)
class RailAction:
    """An ACTION icon (not a content panel) at the bottom of the `workspace_layout` rail, for a command such
    as Save/Delete/Promote. It never appears in the center, is not draggable and stays visible while the side
    panel is collapsed (it lives in the rail column, which never hides)."""
    icon: str
    tooltip: str
    on_click: Callable[[], None]
    color: str = 'primary'
    disabled: bool = False
    mark: Optional[str] = None
