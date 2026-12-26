"""`Dataset`: input values of a project — columns and rows of text —, which requests take at random
({{random:name.column}}) and flows draw one row of, shared by all their steps. Its name is unique in the project,
case-insensitively. Each row keeps its identity, so a run can say which one it used."""
from __future__ import annotations

import dataclasses
import datetime as dt

from feid_quality.shared_kernel.errors import InvalidValue

NAME_MAX = 255
COLUMNS_MAX = 200
ROWS_MAX = 20_000
_BRACES = set('{}')


def name_key(name: str) -> str:
    """What uniqueness compares."""
    return name.strip().casefold()


def random_token(name: str, column: str | None = None) -> str:
    """How a request takes a value of the dataset; without a column, the only one it has."""
    return '{{random:' + name + (f'.{column}' if column is not None else '') + '}}'


@dataclasses.dataclass(frozen=True)
class DatasetRow:
    id: str
    position: int
    values: dict[str, str]      # every column of the dataset

    @property
    def empty(self) -> bool:
        return not any(v.strip() for v in self.values.values())


@dataclasses.dataclass(frozen=True)
class Dataset:
    """Without its rows, which may be many: how many there are."""
    id: str
    project_id: str
    name: str
    columns: tuple[str, ...]
    row_count: int
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime

    def __post_init__(self) -> None:
        if not self.name:
            raise InvalidValue('El nombre del conjunto de datos es obligatorio')
        if len(self.name) > NAME_MAX or _BRACES & set(self.name):
            raise InvalidValue(f'El nombre del conjunto de datos admite hasta {NAME_MAX} caracteres, sin llaves')
        if not self.columns or not self.row_count:
            raise InvalidValue('El conjunto de datos necesita al menos una columna y una fila')
        if self.row_count > ROWS_MAX:
            raise InvalidValue(f'El conjunto de datos admite hasta {ROWS_MAX} filas')

    @property
    def tokens(self) -> tuple[str, ...]:
        """How a request takes its values."""
        whole = (random_token(self.name),) if len(self.columns) == 1 else ()
        return whole + tuple(random_token(self.name, c) for c in self.columns)


def clean_columns(columns) -> tuple[str, ...]:
    cleaned: list[str] = []
    for index, column in enumerate(columns or [], 1):
        name = str(column or '').strip()
        if not name:
            raise InvalidValue(f'La columna {index} no tiene nombre')
        if len(name) > NAME_MAX or _BRACES & set(name):
            raise InvalidValue(f'El nombre de la columna {index} admite hasta {NAME_MAX} caracteres, sin llaves')
        if name in cleaned:
            raise InvalidValue(f'La columna «{name}» está repetida')
        cleaned.append(name)
    if len(cleaned) > COLUMNS_MAX:
        raise InvalidValue(f'El conjunto de datos admite hasta {COLUMNS_MAX} columnas')
    return tuple(cleaned)


def clean_rows(rows, columns: tuple[str, ...], ids) -> tuple[DatasetRow, ...]:
    """`rows`: {id?, values}; `ids` gives an id to a new one. Every value is text; a blank row is left out."""
    cleaned: list[DatasetRow] = []
    taken: set[str] = set()
    for index, row in enumerate(rows or [], 1):
        values = row.get('values') or {}
        unknown = set(values) - set(columns)
        if unknown:
            raise InvalidValue(f'La fila {index} tiene valores de columnas que no existen: {", ".join(sorted(unknown))}')
        row_id = row.get('id')
        if not row_id or row_id in taken:
            row_id = ids()
        found = DatasetRow(row_id, len(cleaned), {c: _text(values.get(c)) for c in columns})
        if not found.empty:
            taken.add(row_id)
            cleaned.append(found)
    return tuple(cleaned)


def _text(value) -> str:
    return '' if value is None else value if isinstance(value, str) else str(value)
