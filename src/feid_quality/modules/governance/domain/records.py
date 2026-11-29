"""Records of `governance` moved from the v1 as they were (see `shared_kernel/records.py`)."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.records import Record


@dataclasses.dataclass(frozen=True)
class ModelProfile(Record):
    """Un modelo de IA conectable (solo el NOMBRE de su secreto) (CR-25)."""


@dataclasses.dataclass(frozen=True)
class UserAccount(Record):
    """Una persona que entra a la aplicación (CR-27)."""


@dataclasses.dataclass(frozen=True)
class Setting(Record):
    """Un ajuste de la instalación; su id es el nombre (CR-27)."""
