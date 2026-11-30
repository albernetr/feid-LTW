"""`Sequence`: a counter that gives a different value every time it is taken — `{{seq:name}}` of a project, or the
`{{seq}}` every project of the installation shares. It goes on where it was left until a person says otherwise."""
from __future__ import annotations

import dataclasses
import datetime as dt
import re

from feid_quality.shared_kernel.errors import InvalidValue

INSTALLATION_ID = '00000000-0000-0000-0000-000000000001'   # {{seq}}: no project and no name
NAME_MAX = FORMAT_MAX = 100
NAME = re.compile(r'[\w.:-]+')                               # what fits inside {{seq:name}}
NUMBER = re.compile(r'\{n(?::0([1-9]|1[0-5]))?\}')           # {n} or {n:04}
VALUE_MAX = 10 ** 15
STEP_MAX = 1_000_000


def name_key(name: str) -> str:
    """What uniqueness compares."""
    return name.strip().casefold()


@dataclasses.dataclass(frozen=True)
class Sequence:
    id: str
    project_id: str | None      # none: the installation's {{seq}}
    name: str
    next_value: int             # what the next one to take it receives
    step: int
    format: str                 # «FAC-{n:04}»; empty: the number as it is
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime

    def __post_init__(self) -> None:
        if self.project_id is None:
            if self.id != INSTALLATION_ID or self.name:
                raise InvalidValue('Un consecutivo con nombre pertenece a un proyecto')
        elif len(self.name) > NAME_MAX or not NAME.fullmatch(self.name):
            raise InvalidValue(f'El nombre del consecutivo es obligatorio: hasta {NAME_MAX} letras, números, «_», «-», '
                               '«.» o «:», sin espacios')
        if not 0 <= self.next_value <= VALUE_MAX:
            raise InvalidValue('El próximo valor debe ser un entero de 0 en adelante')
        if not 1 <= self.step <= STEP_MAX:
            raise InvalidValue('El consecutivo debe avanzar de a 1 o más')
        if self.format and (len(self.format) > FORMAT_MAX or len(NUMBER.findall(self.format)) != 1
                            or set(NUMBER.sub('', self.format)) & set('{}')):
            raise InvalidValue('El formato lleva el número una vez: {n}, o {n:04} para completarlo con ceros '
                               '(p. ej. FAC-{n:04})')

    @property
    def token(self) -> str:
        return '{{seq:' + self.name + '}}' if self.project_id else '{{seq}}'

    def text(self, value: int | None = None) -> str:
        """The value as whoever takes it receives it (by default, the next one)."""
        number = self.next_value if value is None else value
        return NUMBER.sub(lambda m: f'{number:0{m.group(1) or 1}d}', self.format) if self.format else str(number)

    def changed(self, *, by: str, at: dt.datetime, **fields) -> 'Sequence':
        """Nothing changes when the fields are the same."""
        updated = dataclasses.replace(self, **fields)
        if updated == self:
            return self
        return dataclasses.replace(updated, revision=self.revision + 1, updated_by=by, updated_at=at)
