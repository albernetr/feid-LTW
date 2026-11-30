"""SQL implementation of `FeatureRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

import dataclasses

from sqlalchemy import Connection, delete, insert, select, update

from ...domain.feature import Feature, name_key
from .tables import FEATURES

_FIELDS = [f.name for f in dataclasses.fields(Feature)]


class SqlFeatureRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, feature_id: str) -> Feature | None:
        row = self._connection.execute(select(FEATURES).where(FEATURES.c.id == feature_id)).mappings().first()
        return _to_feature(row) if row else None

    def find_by_name(self, project_id: str, name: str) -> Feature | None:
        row = self._connection.execute(select(FEATURES).where(
            FEATURES.c.project_id == project_id, FEATURES.c.name_key == name_key(name))).mappings().first()
        return _to_feature(row) if row else None

    def list(self, project_id: str | None = None) -> list[Feature]:
        query = select(FEATURES).order_by(FEATURES.c.created_at.desc(), FEATURES.c.id)
        if project_id is not None:
            query = query.where(FEATURES.c.project_id == project_id)
        return [_to_feature(row) for row in self._connection.execute(query).mappings()]

    def add(self, feature: Feature) -> None:
        self._connection.execute(insert(FEATURES).values(**_to_row(feature)))

    def update(self, feature: Feature) -> None:
        self._connection.execute(update(FEATURES).where(FEATURES.c.id == feature.id).values(**_to_row(feature)))

    def delete(self, feature_id: str) -> None:
        self._connection.execute(delete(FEATURES).where(FEATURES.c.id == feature_id))

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(FEATURES).where(FEATURES.c.project_id == project_id)).rowcount


def _to_row(feature: Feature) -> dict:
    return {**dataclasses.asdict(feature), 'name_key': name_key(feature.name)}


def _to_feature(row) -> Feature:
    return Feature(**{name: row[name] for name in _FIELDS})
