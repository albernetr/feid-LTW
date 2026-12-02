"""Exploration sessions and their records (data-model.md: exploration_sessions, exploration_records).

A session is free trial work: each send of the workbench (or turn of a conversation) is one record. Records are
not runs: they never count for coverage or reports. A USER session is seen only by its owner; it may belong to a
project or to none (loose work, P13)."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

MAX_RECORDS = 300          # per session; starred records are always kept
MAX_BODY_STORED = 50_000   # characters of a response body kept in a record: what the engine keeps of an answer


class SessionScope(str, enum.Enum):
    USER = 'USER'
    PROJECT = 'PROJECT'


class SessionKind(str, enum.Enum):
    HTTP = 'HTTP'
    UI = 'UI'                      # a browser test tried in the workbench (E6.2b-2c)
    CONVERSATION = 'CONVERSATION'


class SessionStatus(str, enum.Enum):
    OPEN = 'OPEN'
    CLOSED = 'CLOSED'


@dataclasses.dataclass(frozen=True)
class ExplorationSession:
    id: str
    owner_id: str
    kind: SessionKind
    started_at: dt.datetime
    scope: SessionScope = SessionScope.USER
    project_id: str | None = None
    title: str = ''
    environment_id: str | None = None
    test_item_id: str | None = None
    status: SessionStatus = SessionStatus.OPEN
    last_activity_at: dt.datetime | None = None
    attributes: dict = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True)
class ExplorationRecord:
    """`request` is what was sent as the person wrote it ({{secret:...}} stays a reference); `response` is what came
    back, trimmed; `summary` holds what lists and searches need (key, name, status, code, duration)."""
    id: str
    session_id: str
    position: int
    occurred_at: dt.datetime
    request: dict
    response: dict = dataclasses.field(default_factory=dict)
    summary: dict = dataclasses.field(default_factory=dict)
    starred: bool = False
    note: str = ''

    def matches(self, query: str) -> bool:
        query = (query or '').strip().lower()
        return not query or any(query in str(self.summary.get(k) or '').lower() for k in ('key', 'name'))


def trim_response(response: dict) -> dict:
    """The response as it is kept: the body cut at MAX_BODY_STORED, with its real size."""
    body = response.get('body') or ''
    return {**response, 'body': body[:MAX_BODY_STORED], 'size': response.get('size', len(body))}


def to_discard(records: list[ExplorationRecord], keep: int = MAX_RECORDS) -> list[ExplorationRecord]:
    """The unstarred records beyond the newest `keep`."""
    loose = sorted((r for r in records if not r.starred), key=lambda r: (r.occurred_at, r.position), reverse=True)
    return loose[keep:]
