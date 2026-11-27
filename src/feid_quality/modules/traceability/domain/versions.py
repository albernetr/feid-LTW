"""Immutable copy of every version of an artifact. Insert only."""
from __future__ import annotations

import dataclasses
import datetime as dt
from enum import Enum


class VersionOrigin(str, Enum):
    USER = 'USER'
    AGENT = 'AGENT'
    MIGRATION = 'MIGRATION'


@dataclasses.dataclass(frozen=True)
class ArtifactVersion:
    id: str
    artifact_type: str
    artifact_id: str
    version: int
    snapshot: dict          # the whole aggregate
    origin: VersionOrigin
    created_by: str
    created_at: dt.datetime
    change_summary: str | None = None

    def __post_init__(self) -> None:
        if self.version < 1:
            raise ValueError('Versions start at 1')
