"""SQL repositories of the records of `projects` (platform/persistence/records.py)."""
from __future__ import annotations

from sqlalchemy import Connection

from feid_quality.platform.persistence.records import SqlRecordRepository

from ...domain.records import Sequence
from .tables import SEQUENCES


def sequences(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, SEQUENCES, Sequence)
