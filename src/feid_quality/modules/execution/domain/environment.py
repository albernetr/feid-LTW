"""`Environment` (CR-7): where a test runs — its base URL (and the UI one), its variables and how it authenticates
(`AuthProfile`, only NAMES of secrets). Moved from the v1 as it was: the variables and the auth keep their v1
shape, and whatever else the v1 record carried (its component, token renewal state, a saved UI session) stays in
`attributes`, so the v1 reads what it always did."""
from __future__ import annotations

import dataclasses
import datetime as dt

from feid_quality.shared_kernel.errors import InvalidValue

MAX_NAME = 255


@dataclasses.dataclass(frozen=True)
class Environment:
    id: str
    project_id: str
    name: str
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    base_url: str = ''
    ui_base_url: str = ''
    variables: dict = dataclasses.field(default_factory=dict)     # {name: value}
    auth: dict = dataclasses.field(default_factory=dict)          # {type, secret, header, refresh…}: names only
    attributes: dict = dataclasses.field(default_factory=dict)
    revision: int = 1

    def __post_init__(self) -> None:
        if not (self.name or '').strip():
            raise InvalidValue('El ambiente necesita un nombre')
        if len(self.name) > MAX_NAME:
            raise InvalidValue(f'El nombre del ambiente admite hasta {MAX_NAME} caracteres')


def environment_flags(env: dict) -> tuple[bool, bool]:
    """(is_backend, is_frontend): what this environment is meant to be used for. Unset (any environment saved
    before this existed) defaults to both — unrestricted, exactly the old behavior — so nothing that already
    worked silently stops being offered; narrowing it (e.g. a pure frontend dev server like :4200 that has no
    API of its own) is an explicit, opt-in choice."""
    return bool(env.get('is_backend', True)), bool(env.get('is_frontend', True))


def environment_kind_label(env: dict) -> str:
    backend, frontend = environment_flags(env)
    if backend and frontend:
        return 'Backend + Frontend'
    if frontend:
        return 'Frontend'
    return 'Backend' if backend else 'Sin uso declarado'
