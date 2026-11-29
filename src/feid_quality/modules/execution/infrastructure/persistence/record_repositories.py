"""SQL repositories of the records of `execution` (platform/persistence/records.py)."""
from __future__ import annotations

from sqlalchemy import Connection

from feid_quality.platform.persistence.records import SqlRecordRepository

from ...domain.records import Dataset
from .tables import DATASETS


def datasets(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, DATASETS, Dataset)
