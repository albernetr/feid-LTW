"""`Tap` (CR-16): a small proxy on this machine, in front of a component, that lets the traffic through as it is and has
the Observador learn from it. Its port is unique in the installation (two taps may run at once)."""
from __future__ import annotations

import dataclasses
import datetime as dt

from feid_quality.shared_kernel.errors import InvalidValue

MIN_PORT, MAX_PORT, FIRST_PORT = 1024, 65535, 9101


@dataclasses.dataclass(frozen=True)
class Tap:
    id: str
    project_id: str
    name: str                    # the component it observes
    company: str
    owner: str
    listen_port: int
    target: str
    test_item_id: str | None     # the component whose contract names its routes
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime

    def __post_init__(self) -> None:
        if not self.name:
            raise InvalidValue('El nombre del componente es obligatorio')
        if not MIN_PORT <= self.listen_port <= MAX_PORT:
            raise InvalidValue(f'El puerto debe estar entre {MIN_PORT} y {MAX_PORT}')
        if not self.target:
            raise InvalidValue('Falta la dirección del componente destino')


def free_port(taken) -> int:
    """The first port no tap uses."""
    used = set(taken)
    return next(port for port in range(FIRST_PORT, MAX_PORT) if port not in used)
