"""What is done with every table at once."""
from __future__ import annotations

from sqlalchemy import Connection, delete, func, select

from .schema import METADATA


def row_counts(connection: Connection) -> dict[str, int]:
    return {t.name: connection.execute(select(func.count()).select_from(t)).scalar_one() for t in METADATA.sorted_tables}


def wipe(connection: Connection) -> int:
    """Empties every table, whoever refers to another first; the schema (and its migrations) stays. How many rows
    went."""
    return sum(connection.execute(delete(t)).rowcount for t in reversed(METADATA.sorted_tables))
