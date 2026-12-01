"""One layout per screen type (W5). Today:

- `app_shell` (level 0): header + collapsible drawer + content column.
- `workspace_layout` (level 1): document/center splitter vs. side panel with an icon rail, drag to the center,
  tabs or split view. It is mounted INSIDE `app_shell`.
- `DocumentWorkspace` (level 2): a document being written, beside its fields and with the assistant.

The five screen types (list, artifact editor, exploration space, designer, dashboard) are configurations of
these two; each preset is added when the first screen of that type moves here."""
from ._types import Panel, RailAction
from .app_shell import app_shell
from .document_workspace import DocumentWorkspace
from .pages_view import pages_view
from .workspace import WorkspaceHandle, workspace_layout

__all__ = ['Panel', 'RailAction', 'app_shell', 'pages_view', 'DocumentWorkspace', 'workspace_layout', 'WorkspaceHandle']
