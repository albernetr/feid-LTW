"""Records of `execution` moved from the v1 as they were (see `shared_kernel/records.py`)."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.records import Record


@dataclasses.dataclass(frozen=True)
class Dataset(Record):
    """Datos de entrada: columnas y filas (CR-19)."""
