"""The single SQLAlchemy `MetaData` every module registers its tables on, plus the physical types of
persistence-model.md section 1 (same logical type, right column on SQLite and on Azure SQL / SQL Server)."""
from __future__ import annotations

import datetime as dt
import json
from typing import Iterable

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, Integer, MetaData, Unicode, UnicodeText
from sqlalchemy.types import TypeDecorator

NAMING_CONVENTION = {
    'ix': 'ix_%(table_name)s_%(column_0_N_name)s',
    'uq': 'uq_%(table_name)s_%(column_0_N_name)s',
    'ck': 'ck_%(table_name)s_%(constraint_name)s',
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
    'pk': 'pk_%(table_name)s',
}

METADATA = MetaData(naming_convention=NAMING_CONVENTION)

UUID = Unicode(36)          # TEXT on SQLite, NVARCHAR(36) on SQL Server; an id may also be a given text
ArtifactRef = Unicode(64)   # any artifact's id: a UUID, or a longer one (an observed interface's is a sha1, 40)
Name = Unicode(255)
Key = Unicode(128)
LongText = UnicodeText      # TEXT / NVARCHAR(MAX)
Flag = Boolean              # INTEGER 0/1 / BIT
Number = Integer
BigNumber = BigInteger


class UtcTimestamp(TypeDecorator):
    """Aware datetime in UTC. Stored without zone (ISO text on SQLite, DATETIME2 on SQL Server) and always
    returned aware, so no naive datetime ever leaves persistence."""
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError('UtcTimestamp needs an aware datetime')
        return value.astimezone(dt.timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            value = dt.datetime.fromisoformat(value)
        return value.replace(tzinfo=dt.timezone.utc)


class Json(TypeDecorator):
    """JSON value stored as text. Pair every column with `json_checks(...)` so the database rejects invalid JSON."""
    impl = UnicodeText
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else json.dumps(value, ensure_ascii=False, sort_keys=True)

    def process_result_value(self, value, dialect):
        return None if value is None else json.loads(value)


def enum_column_type(values: Iterable[str]) -> Unicode:
    """NVARCHAR(32) for an enumeration; pair it with `enum_check`."""
    longest = max(len(v) for v in values)
    if longest > 32:
        raise ValueError('Enumeration values must fit in 32 characters')
    return Unicode(32)


def enum_check(column: str, values: Iterable[str]) -> CheckConstraint:
    allowed = ', '.join(f"'{v}'" for v in values)
    return CheckConstraint(f'"{column}" IN ({allowed})', name=f'{column}_enum')


def json_checks(column: str, *, nullable: bool = True) -> list[CheckConstraint]:
    """`json_valid` on SQLite, `ISJSON` on SQL Server; only the one of the active dialect is emitted."""
    null = f'{column} IS NULL OR ' if nullable else ''
    return [
        CheckConstraint(f'{null}json_valid({column})', name=f'{column}_json').ddl_if(dialect='sqlite'),
        CheckConstraint(f'{null}ISJSON("{column}", VALUE) = 1', name=f'{column}_json').ddl_if(dialect='mssql'),
    ]


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)
