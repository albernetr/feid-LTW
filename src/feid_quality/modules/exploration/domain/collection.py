"""`Collection` (E6.2b-2f): the second level of permanence of what is tried in the workbench (decision of 2026-11-28).

1. The history (`ExplorationRecord`): every try, automatic, personal, trimmed — it never counts.
2. A collection: what someone keeps to have it at hand without it being a test of the project — personal or
   shared with the project, re-runnable, with a pinned response and notes when wanted (a «page»). It never counts.
3. A test of the project (`materialization`): versioned, in flows and suites, implementing test cases — it counts.

An item can be converted into a test; it remembers which one, and stays in its collection."""
from __future__ import annotations

import dataclasses
import datetime as dt

from feid_quality.shared_kernel.errors import InvalidValue

from .session import SessionKind, SessionScope, trim_response

MAX_TITLE = 255
MAX_FOLDER = 1000


@dataclasses.dataclass(frozen=True)
class Collection:
    id: str
    owner_id: str
    title: str
    created_at: dt.datetime
    updated_at: dt.datetime
    scope: SessionScope = SessionScope.USER      # USER: only its owner sees it · PROJECT: shared with the project
    project_id: str | None = None                # required when shared; a personal one may be loose
    description: str = ''
    attributes: dict = dataclasses.field(default_factory=dict)

    def __post_init__(self) -> None:
        if not (self.title or '').strip():
            raise InvalidValue('La colección necesita un nombre')
        if len(self.title) > MAX_TITLE:
            raise InvalidValue(f'El nombre de la colección admite hasta {MAX_TITLE} caracteres')
        if self.scope is SessionScope.PROJECT and not self.project_id:
            raise InvalidValue('Una colección compartida pertenece a un proyecto')

    @property
    def shared(self) -> bool:
        return self.scope is SessionScope.PROJECT

    def visible_to(self, actor_id: str) -> bool:
        """A shared collection is the project's; a personal one, only its owner's."""
        return self.shared or self.owner_id == actor_id


@dataclasses.dataclass(frozen=True)
class CollectionItem:
    id: str
    collection_id: str
    position: int
    kind: SessionKind
    title: str
    request: dict                                 # what is run again: the tab's draft, as it was typed
    created_by: str
    created_at: dt.datetime
    updated_at: dt.datetime
    response: dict = dataclasses.field(default_factory=dict)   # the pinned response (empty: none pinned)
    summary: dict = dataclasses.field(default_factory=dict)    # status, http_status, duration_ms… of the pinned one
    note: str = ''
    source_record_id: str | None = None           # the history record it came from, if any
    converted_to: str | None = None               # the test of the project it was converted into, if any
    folder: str = ''                              # 'Usuarios / Admin': where it goes in its collection (WB-10)

    def __post_init__(self) -> None:
        if not (self.title or '').strip():
            raise InvalidValue('El elemento necesita un nombre')
        if not isinstance(self.request, dict) or not self.request:
            raise InvalidValue('El elemento necesita lo que se ejecuta')
        if len(self.folder) > MAX_FOLDER:
            raise InvalidValue(f'La carpeta admite hasta {MAX_FOLDER} caracteres')

    @property
    def pinned(self) -> bool:
        return bool(self.response)


def pin(response: dict | None) -> dict:
    """A response kept with an item: trimmed like the history's."""
    return trim_response(response) if response else {}


# --------------------------------------------------------------------------- folders (WB-17)
SEPARATOR = ' / '


def clean_folder(path: str | None) -> str:
    """'A/ B //C' -> 'A / B / C': its names, trimmed, without empty ones."""
    return SEPARATOR.join(p.strip() for p in (path or '').replace(SEPARATOR, '/').split('/') if p.strip())


def parent_of(path: str) -> str:
    return SEPARATOR.join(path.split(SEPARATOR)[:-1]) if path else ''


def inside(path: str, folder: str) -> bool:
    """Whether `path` is `folder` or one of its subfolders."""
    return bool(folder) and (path == folder or path.startswith(folder + SEPARATOR))


def moved(path: str, folder: str, to: str) -> str:
    """`path`, when `folder` becomes `to` (its subfolders go with it)."""
    if not inside(path, folder):
        return path
    rest = path[len(folder):]
    return to + rest if to else rest[len(SEPARATOR):]


def folders_of(collection: 'Collection', items) -> list[str]:
    """Every folder of a collection — the empty ones it keeps and those of its items, with their ancestors — in order."""
    found = set()
    for path in [*(collection.attributes.get('folders') or []), *(i.folder for i in items)]:
        parts = path.split(SEPARATOR) if path else []
        found.update(SEPARATOR.join(parts[:n]) for n in range(1, len(parts) + 1))
    return sorted(found, key=lambda p: [s.casefold() for s in p.split(SEPARATOR)])
