"""Idempotency keys for writes: the same (actor, key) returns the stored answer instead of repeating the
change. Mandatory for non-human actors (capability-registry.md section 1)."""
from __future__ import annotations

from sqlalchemy import Column, Connection, PrimaryKeyConstraint, Table, insert, select

from feid_quality.platform.persistence.schema import METADATA, UUID, Json, Key, UtcTimestamp, json_checks, utc_now

IDEMPOTENCY_KEYS = Table(
    'idempotency_keys', METADATA,
    Column('actor_id', UUID, nullable=False),
    Column('idempotency_key', Key, nullable=False),
    Column('capability_id', Key, nullable=False),
    Column('response', Json, nullable=False),
    Column('created_at', UtcTimestamp, nullable=False),
    PrimaryKeyConstraint('actor_id', 'idempotency_key'),
    *json_checks('response', nullable=False),
)


def stored_response(connection: Connection, actor_id: str, key: str) -> tuple[str, dict] | None:
    row = connection.execute(select(IDEMPOTENCY_KEYS.c.capability_id, IDEMPOTENCY_KEYS.c.response).where(
        IDEMPOTENCY_KEYS.c.actor_id == actor_id, IDEMPOTENCY_KEYS.c.idempotency_key == key)).first()
    return (row.capability_id, row.response) if row else None


def store_response(connection: Connection, actor_id: str, key: str, capability_id: str, response: dict) -> None:
    connection.execute(insert(IDEMPOTENCY_KEYS).values(actor_id=actor_id, idempotency_key=key,
                                                       capability_id=capability_id, response=response,
                                                       created_at=utc_now()))
