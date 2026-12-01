"""The settings of the installation: a name and its value (CR-27)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection, delete, insert, select, update

from .tables import SETTINGS

S = SETTINGS.c


class SqlSettings:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, name: str):
        return self._connection.execute(select(S.value).where(S.id == name)).scalar()

    def put(self, name: str, value, *, by: str, at: dt.datetime) -> None:
        values = {'value': value, 'updated_by': by, 'updated_at': at}
        if self._connection.execute(update(SETTINGS).where(S.id == name).values(**values)).rowcount == 0:
            self._connection.execute(insert(SETTINGS).values(id=name, **values))

    def forget(self, name: str) -> None:
        self._connection.execute(delete(SETTINGS).where(S.id == name))

    def starting_with(self, prefix: str) -> dict:
        query = select(S.id, S.value).where(S.id.startswith(prefix, autoescape=True))
        return dict(self._connection.execute(query).tuples().all())
