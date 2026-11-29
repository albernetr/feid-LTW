"""Records of `projects` moved from the v1 as they were (see `shared_kernel/records.py`)."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.records import Record


@dataclasses.dataclass(frozen=True)
class Feature(Record):
    """Funcionalidad de negocio: agrupa flujos y casos (CR-12)."""


@dataclasses.dataclass(frozen=True)
class Sequence(Record):
    """Consecutivo con nombre ({{seq:nombre}}); su id es el nombre (CR-18)."""
