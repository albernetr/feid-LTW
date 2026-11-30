"""What this installation runs on."""
from __future__ import annotations

import platform
import sys
from importlib import metadata

PACKAGES = ('nicegui', 'httpx', 'playwright', 'jsonschema', 'PyYAML', 'keyring', 'SQLAlchemy', 'alembic', 'pydantic')


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return 'n/d'


def versions() -> dict:
    return {'python': sys.version, 'platform': platform.platform(), 'versions': {p: _version(p) for p in PACKAGES}}
