"""Where the screens keep the files a document or a field carries (CR-10)."""
from __future__ import annotations

import base64

from feid_quality.entrypoints.web import session


def store(raw: bytes, filename: str, content_type: str | None) -> dict:
    """{id, filename, content_type, size}."""
    return session.invoke('representation.files.store', {
        'filename': filename or 'archivo', 'content_type': content_type or '',
        'content_base64': base64.b64encode(raw).decode('ascii')})['file']
