"""SQL repositories of the records of `exploration` (platform/persistence/records.py)."""
from __future__ import annotations

from sqlalchemy import Connection

from feid_quality.platform.persistence.records import SqlRecordRepository

from ...domain.records import Tap, ObservedInterface, ConversationExploration
from .tables import TAPS, OBSERVED_INTERFACES, CONVERSATION_EXPLORATIONS


def taps(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, TAPS, Tap)

def interfaces(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, OBSERVED_INTERFACES, ObservedInterface)

def conversations(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, CONVERSATION_EXPLORATIONS, ConversationExploration)
