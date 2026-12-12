"""`Mock` (WB-23): a small server on this machine that answers as a component's contract says, instead of forwarding
(that is a tap). Its port is unique in the installation, shared with the taps. What it answers with, and in which order
of preference, is `mock_response`."""
from __future__ import annotations

import dataclasses
import datetime as dt

from feid_quality.shared_kernel.errors import InvalidValue

from .tap import MAX_PORT, MIN_PORT


@dataclasses.dataclass(frozen=True)
class Mock:
    id: str
    project_id: str
    name: str
    listen_port: int
    test_item_id: str            # the component whose contract it answers for
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime

    def __post_init__(self) -> None:
        if not self.name:
            raise InvalidValue('El mock necesita un nombre')
        if not MIN_PORT <= self.listen_port <= MAX_PORT:
            raise InvalidValue(f'El puerto debe estar entre {MIN_PORT} y {MAX_PORT}')
        if not self.test_item_id:
            raise InvalidValue('El mock responde por el contrato de un componente: falta elegirlo')
