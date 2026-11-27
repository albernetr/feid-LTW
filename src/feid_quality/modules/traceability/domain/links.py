"""`TraceLink`: a typed link between two artifacts, with the version of each end (data-model.md, trace_links).
A link is unique by source, target and type."""
from __future__ import annotations

import dataclasses
import datetime as dt
from enum import Enum

from feid_quality.shared_kernel.errors import InvalidValue


class LinkType(str, Enum):
    VERIFIES = 'VERIFIES'
    IMPLEMENTS = 'IMPLEMENTS'
    EXECUTES = 'EXECUTES'
    DETECTED_IN = 'DETECTED_IN'
    DERIVED_FROM = 'DERIVED_FROM'
    DEPENDS_ON = 'DEPENDS_ON'


class LinkOrigin(str, Enum):
    EXPLICIT = 'EXPLICIT'
    DERIVED = 'DERIVED'
    MIGRATED = 'MIGRATED'


@dataclasses.dataclass(frozen=True)
class TraceLink:
    id: str
    project_id: str
    link_type: LinkType
    source_type: str
    source_id: str
    target_type: str
    target_id: str
    created_by: str
    created_at: dt.datetime
    source_version: int | None = None
    target_version: int | None = None
    origin: LinkOrigin = LinkOrigin.EXPLICIT

    def __post_init__(self) -> None:
        if (self.source_type, self.source_id) == (self.target_type, self.target_id):
            raise InvalidValue('Un artefacto no se puede vincular consigo mismo')
