"""Use cases of the datasets of a project, and reading one from a file (CR-19)."""
from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import io
import json
import random
import uuid
from typing import Protocol

from feid_quality.shared_kernel.errors import Conflict, InvalidValue, NotFound

from ..domain.dataset import ROWS_MAX, Dataset, DatasetRow, clean_columns, clean_rows

MAX_DATASET_BYTES = 10_000_000
DELIMITERS = ',;\t|'


class DatasetRepository(Protocol):
    def get(self, dataset_id: str) -> Dataset | None: ...
    def find_by_name(self, project_id: str, name: str) -> Dataset | None: ...
    def list(self, project_id: str | None = None) -> list[Dataset]: ...
    def rows(self, dataset_id: str) -> list[DatasetRow]: ...
    def row_at(self, dataset_id: str, position: int) -> DatasetRow | None: ...
    def add(self, dataset: Dataset, rows: tuple[DatasetRow, ...]) -> None: ...
    def update(self, dataset: Dataset, rows: tuple[DatasetRow, ...]) -> None: ...
    def delete(self, dataset_id: str) -> None: ...


def _ids() -> str:
    return str(uuid.uuid4())


def _check_name_free(repository: DatasetRepository, dataset: Dataset) -> None:
    found = repository.find_by_name(dataset.project_id, dataset.name)
    if found is not None and found.id != dataset.id:
        raise Conflict(f'Ya existe un conjunto de datos llamado «{found.name}» en este proyecto')


def create(repository: DatasetRepository, *, project_id: str, name: str, columns, rows, by: str, at: dt.datetime,
           dataset_id: str | None = None) -> Dataset:
    """`rows`: {id?, values}."""
    if dataset_id and repository.get(dataset_id) is not None:
        raise Conflict('Ya existe un conjunto de datos con ese id', dataset_id=dataset_id)
    columns = clean_columns(columns)
    cleaned = clean_rows([{'values': r.get('values')} for r in rows], columns, _ids)   # rows of its own
    dataset = Dataset(id=dataset_id or _ids(), project_id=project_id, name=(name or '').strip(), columns=columns,
                      row_count=len(cleaned), revision=1, created_by=by, created_at=at, updated_by=by, updated_at=at)
    _check_name_free(repository, dataset)
    repository.add(dataset, cleaned)
    return dataset


def require(repository: DatasetRepository, project_id: str, dataset_id: str) -> Dataset:
    found = repository.get(dataset_id)
    if found is None or found.project_id != project_id:
        raise NotFound('Conjunto de datos inexistente', dataset_id=dataset_id)
    return found


def update(repository: DatasetRepository, dataset_id: str, *, project_id: str, name: str, columns, rows, by: str,
           at: dt.datetime) -> Dataset:
    """What it holds is replaced; a row that comes with the id it had stays the same row."""
    current = require(repository, project_id, dataset_id)
    before = repository.rows(dataset_id)
    own = {r.id for r in before}
    columns = clean_columns(columns)
    cleaned = clean_rows([{**r, 'id': r.get('id') if r.get('id') in own else None} for r in rows], columns, _ids)
    changed = Dataset(id=current.id, project_id=current.project_id, name=(name or '').strip(), columns=columns,
                      row_count=len(cleaned), revision=current.revision + 1, created_by=current.created_by,
                      created_at=current.created_at, updated_by=by, updated_at=at)
    if (changed.name, changed.columns, list(cleaned)) == (current.name, current.columns, before):
        return current
    _check_name_free(repository, changed)
    repository.update(changed, cleaned)
    return changed


def put(repository, dataset: Dataset, rows: list[DatasetRow]) -> Dataset:
    """What comes from another installation (a package): added, or replacing the one with its id. Its rows keep
    theirs."""
    columns = clean_columns(dataset.columns)
    kept = clean_rows([{'id': r.id, 'values': r.values} for r in sorted(rows, key=lambda r: r.position)], columns,
                      _ids)
    dataset = dataclasses.replace(dataset, name=dataset.name.strip(), columns=columns, row_count=len(kept))
    (repository.add if repository.get(dataset.id) is None else repository.update)(dataset, kept)
    return dataset


def delete(repository: DatasetRepository, dataset_id: str, *, project_id: str) -> Dataset:
    found = require(repository, project_id, dataset_id)
    repository.delete(dataset_id)
    return found


def random_row(repository: DatasetRepository, dataset: Dataset | None) -> DatasetRow | None:
    return repository.row_at(dataset.id, random.randrange(dataset.row_count)) if dataset else None


# --------------------------------------------------------------------------- from a file

def parse_dataset_file(filename: str, content: bytes) -> tuple[list[str], list[dict]]:
    """(columns, rows) of a .txt (a value per line: one column «valor»), a .csv (its first line names the columns;
    separated by commas, semicolons, tabs or bars) or a .json (a list of objects, or of loose values). Every value
    stays as text."""
    if len(content) > MAX_DATASET_BYTES:
        raise InvalidValue(f'El archivo supera el máximo de {MAX_DATASET_BYTES // 1_000_000} MB.')
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise InvalidValue('El archivo debe estar en texto UTF-8.')
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if extension == 'json':
        columns, rows = _from_json(text)
    elif extension == 'csv':
        columns, rows = _from_csv(text)
    else:   # .txt, or any other text
        columns, rows = ['valor'], [{'valor': line.strip()} for line in text.splitlines()]
    rows = [r for r in rows if any(v.strip() for v in r.values())]
    if not rows:
        raise InvalidValue('El archivo no tiene filas de datos (más allá del encabezado, si aplica).')
    if len(rows) > ROWS_MAX:
        raise InvalidValue(f'El archivo supera el máximo de {ROWS_MAX} filas.')
    return list(clean_columns(columns)), rows


def _from_json(text: str) -> tuple[list[str], list[dict]]:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InvalidValue(f'El JSON no es válido: {exc}')
    if not isinstance(data, list) or not data:
        raise InvalidValue('El JSON debe ser una lista no vacía de objetos o de valores.')
    objects = [isinstance(x, dict) for x in data]
    if not any(objects):
        return ['valor'], [{'valor': _as_text(v)} for v in data]
    if not all(objects):
        raise InvalidValue('El JSON mezcla objetos y valores sueltos: usa solo una de las dos formas.')
    columns = list(dict.fromkeys(key.strip() for row in data for key in row))
    if not columns:
        raise InvalidValue('Los objetos de la lista no tienen campos.')
    return columns, [{**dict.fromkeys(columns, ''), **{k.strip(): _as_text(v) for k, v in row.items()}} for row in data]


def _as_text(value) -> str:
    return '' if value is None else value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _from_csv(text: str) -> tuple[list[str], list[dict]]:
    header = next((line for line in text.splitlines() if line.strip()), '')
    delimiter = max(DELIMITERS, key=header.count)   # a tie is won by the comma
    try:
        lines = [line for line in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in line)]
    except csv.Error as exc:
        raise InvalidValue(f'El CSV no es válido: {exc}')
    if not lines:
        raise InvalidValue('El CSV está vacío.')
    columns = [c.strip() for c in lines[0]]
    while columns and not columns[-1]:   # what a spreadsheet leaves at the end
        columns.pop()
    if not columns:
        raise InvalidValue('La primera fila del CSV debe traer los nombres de columna.')
    clean_columns(columns)   # repeated ones would hide each other's values
    for number, line in enumerate(lines[1:], 2):
        if any(c.strip() for c in line[len(columns):]):
            raise InvalidValue(f'La fila {number} del CSV tiene más valores que columnas.')
    return columns, [{c: line[i].strip() if i < len(line) else '' for i, c in enumerate(columns)} for line in lines[1:]]
