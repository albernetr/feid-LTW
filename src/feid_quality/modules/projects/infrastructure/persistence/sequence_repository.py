"""SQL implementation of `SequenceRepository`, bound to the connection of the current unit of work."""
from __future__ import annotations

import dataclasses
import datetime as dt

from sqlalchemy import Connection, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from ...domain.sequence import Sequence, name_key
from .tables import SEQUENCES

_FIELDS = [f.name for f in dataclasses.fields(Sequence)]


class SqlSequenceRepository:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def get(self, sequence_id: str) -> Sequence | None:
        return self._one(SEQUENCES.c.id == sequence_id)

    def find_by_name(self, project_id: str, name: str) -> Sequence | None:
        return self._one(SEQUENCES.c.project_id == project_id, SEQUENCES.c.name_key == name_key(name))

    def list(self, project_id: str) -> list[Sequence]:
        """By name."""
        query = select(SEQUENCES).where(SEQUENCES.c.project_id == project_id).order_by(SEQUENCES.c.name_key)
        return [_to_sequence(row) for row in self._connection.execute(query).mappings()]

    def add(self, sequence: Sequence) -> None:
        self._connection.execute(insert(SEQUENCES).values(**_to_row(sequence)))

    def add_unless_there(self, sequence: Sequence) -> Sequence:
        """Two that take the same new name at once end up with the same sequence."""
        try:
            with self._connection.begin_nested():
                self.add(sequence)
            return sequence
        except IntegrityError:
            found = self.get(sequence.id) if sequence.project_id is None else \
                self.find_by_name(sequence.project_id, sequence.name)
            if found is None:
                raise
            return found

    def update(self, sequence: Sequence, *, next_value: bool) -> None:
        """Without `next_value`, the one it has stays: it may have advanced since it was read."""
        values = _to_row(sequence)
        if not next_value:
            del values['next_value']
        self._connection.execute(update(SEQUENCES).where(SEQUENCES.c.id == sequence.id).values(**values))

    def advance(self, sequence: Sequence, at: dt.datetime) -> int:
        """Advances it in the database itself and answers the value it gave, so two can never receive the same."""
        row = SEQUENCES.c.id == sequence.id
        self._connection.execute(update(SEQUENCES).where(row).values(
            next_value=SEQUENCES.c.next_value + SEQUENCES.c.step, updated_at=at))
        after, step = self._connection.execute(select(SEQUENCES.c.next_value, SEQUENCES.c.step).where(row)).one()
        return after - step

    def delete(self, sequence_id: str) -> None:
        self._connection.execute(delete(SEQUENCES).where(SEQUENCES.c.id == sequence_id))

    def delete_for_project(self, project_id: str) -> int:
        return self._connection.execute(delete(SEQUENCES).where(SEQUENCES.c.project_id == project_id)).rowcount

    def _one(self, *conditions) -> Sequence | None:
        row = self._connection.execute(select(SEQUENCES).where(*conditions)).mappings().first()
        return _to_sequence(row) if row else None


def _to_row(sequence: Sequence) -> dict:
    return {**dataclasses.asdict(sequence), 'name_key': name_key(sequence.name)}


def _to_sequence(row) -> Sequence:
    return Sequence(**{name: row[name] for name in _FIELDS})
