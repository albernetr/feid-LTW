"""Records of `exploration` moved from the v1 as they were (see `shared_kernel/records.py`)."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.records import Record


@dataclasses.dataclass(frozen=True)
class Tap(Record):
    """Proxy local que observa el tráfico de un componente (CR-16)."""


@dataclasses.dataclass(frozen=True)
class ObservedInterface(Record):
    """Esquema aprendido de una interfaz, su línea base y los cambios detectados (CR-16)."""


@dataclasses.dataclass(frozen=True)
class ConversationExploration(Record):
    """Mapa de caminos de un bot (CR-15)."""
