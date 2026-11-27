"""Domain events outbox (persistence-model.md section 4). A capability writes its events in the same
transaction as its changes; after the commit, `EventBus.dispatch_pending` delivers them to in-process
subscribers. If the process dies in between, the events stay in the outbox and are delivered on the next run
(at least once: subscribers must be idempotent)."""
from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from typing import Callable

from sqlalchemy import Column, Connection, Engine, Index, Table, insert, select, update

from feid_quality.platform.persistence.schema import METADATA, UUID, Json, Key, UtcTimestamp, json_checks, utc_now

_log = logging.getLogger(__name__)

OUTBOX = Table(
    'domain_events_outbox', METADATA,
    Column('id', UUID, primary_key=True),
    Column('occurred_at', UtcTimestamp, nullable=False),
    Column('event_type', Key, nullable=False),
    Column('aggregate_type', Key, nullable=False),
    Column('aggregate_id', UUID, nullable=False),
    Column('correlation_id', UUID, nullable=False),
    Column('payload', Json, nullable=False),
    Column('processed_at', UtcTimestamp),
    *json_checks('payload', nullable=False),
    Index(None, 'processed_at', 'occurred_at'),
)

EventHandler = Callable[[dict], None]


def append_event(connection: Connection, *, event_type: str, aggregate_type: str, aggregate_id: str,
                 payload: dict, correlation_id: str) -> str:
    event_id = str(uuid.uuid4())
    connection.execute(insert(OUTBOX).values(
        id=event_id, occurred_at=utc_now(), event_type=event_type, aggregate_type=aggregate_type,
        aggregate_id=aggregate_id, correlation_id=correlation_id, payload=payload))
    return event_id


class EventBus:
    """In-process delivery of outbox events. A failing subscriber leaves its event pending for the next
    dispatch; it never breaks the capability that produced it."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[EventHandler]] = defaultdict(list)

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        self._subscribers[event_type].append(handler)

    def dispatch_pending(self, engine: Engine, *, limit: int = 100) -> int:
        with engine.connect() as connection:
            pending = connection.execute(
                select(OUTBOX).where(OUTBOX.c.processed_at.is_(None)).order_by(OUTBOX.c.occurred_at).limit(limit)
            ).mappings().all()
        delivered = 0
        for row in pending:
            event = dict(row)
            try:
                for handler in self._subscribers.get(event['event_type'], []):
                    handler(event)
            except Exception:
                _log.exception('Event %s (%s) stays pending', event['id'], event['event_type'])
                continue
            with engine.begin() as connection:
                connection.execute(update(OUTBOX).where(OUTBOX.c.id == event['id']).values(processed_at=utc_now()))
            delivered += 1
        return delivered
