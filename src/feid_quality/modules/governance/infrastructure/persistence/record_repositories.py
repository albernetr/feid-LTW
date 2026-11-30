"""SQL repositories of the records of `governance` (platform/persistence/records.py)."""
from __future__ import annotations

from sqlalchemy import Connection

from feid_quality.platform.persistence.records import SqlRecordRepository

from ...domain.records import UserAccount, Setting
from .tables import USER_ACCOUNTS, SETTINGS


def users(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, USER_ACCOUNTS, UserAccount)

def settings(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, SETTINGS, Setting)
