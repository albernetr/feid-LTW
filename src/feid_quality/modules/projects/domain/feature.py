"""`Feature`: a business capability of a project («Checkout»), which may cross several components and is validated by
one or more flows. Its name is unique in the project, case-insensitively."""
from __future__ import annotations

import dataclasses
import datetime as dt

from feid_quality.shared_kernel.errors import InvalidValue

NAME_MAX = REFERENCE_MAX = 255


def name_key(name: str) -> str:
    """What uniqueness compares."""
    return name.strip().casefold()


@dataclasses.dataclass(frozen=True)
class Feature:
    id: str
    project_id: str
    name: str
    description: str
    external_ref: str      # what it is in the team's tracker
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime

    def __post_init__(self) -> None:
        if not self.name:
            raise InvalidValue('El nombre de la funcionalidad es obligatorio')
        if len(self.name) > NAME_MAX:
            raise InvalidValue(f'El nombre de la funcionalidad admite como máximo {NAME_MAX} caracteres')
        if len(self.external_ref) > REFERENCE_MAX:
            raise InvalidValue(f'La referencia externa admite como máximo {REFERENCE_MAX} caracteres')

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'Feature':
        """Nothing changes when the fields are the same."""
        updated = dataclasses.replace(self, **fields)
        if updated == self:
            return self
        return dataclasses.replace(updated, revision=self.revision + 1, updated_by=by, updated_at=at)
