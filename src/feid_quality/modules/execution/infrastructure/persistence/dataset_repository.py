"""SQL implementation of `DatasetRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

from sqlalchemy import Connection, delete, func, insert, select, update

from ...domain.dataset import Dataset, DatasetRow, name_key
from .tables import DATASET_ROWS, DATASETS


class SqlDatasetRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, dataset_id: str) -> Dataset | None:
        return self._one(DATASETS.c.id == dataset_id)

    def find_by_name(self, project_id: str, name: str) -> Dataset | None:
        return self._one(DATASETS.c.project_id == project_id, DATASETS.c.name_key == name_key(name))

    def list(self, project_id: str | None = None) -> list[Dataset]:
        """Newest first."""
        query = _query().order_by(DATASETS.c.created_at.desc(), DATASETS.c.id)
        if project_id is not None:
            query = query.where(DATASETS.c.project_id == project_id)
        return [_to_dataset(row) for row in self._connection.execute(query).mappings()]

    def rows(self, dataset_id: str) -> list[DatasetRow]:
        query = select(DATASET_ROWS).where(DATASET_ROWS.c.dataset_id == dataset_id).order_by(DATASET_ROWS.c.position)
        return [_to_row(row) for row in self._connection.execute(query).mappings()]

    def row_at(self, dataset_id: str, position: int) -> DatasetRow | None:
        row = self._connection.execute(select(DATASET_ROWS).where(
            DATASET_ROWS.c.dataset_id == dataset_id, DATASET_ROWS.c.position == position)).mappings().first()
        return _to_row(row) if row else None

    def add(self, dataset: Dataset, rows: tuple[DatasetRow, ...]) -> None:
        self._connection.execute(insert(DATASETS).values(**_values(dataset)))
        self._add_rows(dataset.id, rows)

    def update(self, dataset: Dataset, rows: tuple[DatasetRow, ...]) -> None:
        self._connection.execute(update(DATASETS).where(DATASETS.c.id == dataset.id).values(**_values(dataset)))
        self._connection.execute(delete(DATASET_ROWS).where(DATASET_ROWS.c.dataset_id == dataset.id))
        self._add_rows(dataset.id, rows)

    def delete(self, dataset_id: str) -> None:
        self._connection.execute(delete(DATASET_ROWS).where(DATASET_ROWS.c.dataset_id == dataset_id))
        self._connection.execute(delete(DATASETS).where(DATASETS.c.id == dataset_id))

    def delete_for_project(self, project_id: str) -> int:
        own = select(DATASETS.c.id).where(DATASETS.c.project_id == project_id)
        self._connection.execute(delete(DATASET_ROWS).where(DATASET_ROWS.c.dataset_id.in_(own)))
        return self._connection.execute(delete(DATASETS).where(DATASETS.c.project_id == project_id)).rowcount

    def _add_rows(self, dataset_id: str, rows: tuple[DatasetRow, ...]) -> None:
        self._connection.execute(insert(DATASET_ROWS), [
            {'id': r.id, 'dataset_id': dataset_id, 'position': r.position, 'data': r.values} for r in rows])

    def _one(self, *conditions) -> Dataset | None:
        row = self._connection.execute(_query().where(*conditions)).mappings().first()
        return _to_dataset(row) if row else None


def _query():
    count = select(func.count()).select_from(DATASET_ROWS).where(DATASET_ROWS.c.dataset_id == DATASETS.c.id)
    return select(DATASETS, count.scalar_subquery().label('row_count'))


def _values(dataset: Dataset) -> dict:
    return {'id': dataset.id, 'project_id': dataset.project_id, 'name': dataset.name,
            'name_key': name_key(dataset.name), 'columns': list(dataset.columns), 'revision': dataset.revision,
            'created_by': dataset.created_by, 'created_at': dataset.created_at, 'updated_by': dataset.updated_by,
            'updated_at': dataset.updated_at}


def _to_dataset(row) -> Dataset:
    return Dataset(id=row['id'], project_id=row['project_id'], name=row['name'], columns=tuple(row['columns']),
                   row_count=row['row_count'], revision=row['revision'], created_by=row['created_by'],
                   created_at=row['created_at'], updated_by=row['updated_by'], updated_at=row['updated_at'])


def _to_row(row) -> DatasetRow:
    return DatasetRow(id=row['id'], position=row['position'], values=dict(row['data']))
