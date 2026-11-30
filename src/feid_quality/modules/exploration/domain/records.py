"""Records of `exploration` moved from the v1 as they were (see `shared_kernel/records.py`)."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.records import Record


@dataclasses.dataclass(frozen=True)
class ConversationExploration(Record):
    """Mapa de caminos de un bot (CR-15)."""
