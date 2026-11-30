"""SQL repositories of the records of `exploration` (platform/persistence/records.py)."""
from __future__ import annotations

from sqlalchemy import Connection

from feid_quality.platform.persistence.records import SqlRecordRepository

from ...domain.records import ConversationExploration
from .tables import CONVERSATION_EXPLORATIONS


def conversations(connection: Connection) -> SqlRecordRepository:
    return SqlRecordRepository(connection, CONVERSATION_EXPLORATIONS, ConversationExploration)
