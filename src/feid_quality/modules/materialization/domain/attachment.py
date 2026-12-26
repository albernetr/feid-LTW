"""A file a request sends (multipart): kept in the database, inside its project, so a test carries only its id and
runs the same on any machine. It never changes: a different file is another attachment."""
from __future__ import annotations

import dataclasses
import datetime as dt

MB = 1024 * 1024


@dataclasses.dataclass(frozen=True)
class Attachment:
    id: str
    project_id: str | None          # none: a draft of the bench outside any project
    filename: str
    content_type: str
    size: int
    content: bytes
    created_by: str
    created_at: dt.datetime

    def reference(self) -> dict:
        """What a multipart part keeps of it (never its content)."""
        return {'attachment_id': self.id, 'filename': self.filename, 'content_type': self.content_type,
                'size': self.size}


def too_big(size: int, limit_mb: float) -> str | None:
    """Why `size` bytes do not fit in `limit_mb` megabytes, or None."""
    if size <= limit_mb * MB:
        return None
    return f'pesa {size / MB:.1f} MB y el límite es {limit_mb:g} MB'
