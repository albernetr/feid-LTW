"""What this installation runs on."""
from __future__ import annotations

import platform
import sys
import tomllib
from importlib import metadata
from pathlib import Path

PACKAGES = ('nicegui', 'httpx', 'playwright', 'jsonschema', 'PyYAML', 'keyring', 'SQLAlchemy', 'alembic', 'pydantic')


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return 'n/d'


def product_version() -> str:
    """This product's version: the installed package's, or pyproject.toml's when it runs from its sources."""
    try:
        return metadata.version('feid-quality')
    except metadata.PackageNotFoundError:
        pass
    project = Path(__file__).resolve().parents[4] / 'pyproject.toml'
    try:
        return tomllib.loads(project.read_text(encoding='utf-8'))['project']['version']
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return 'dev'


def versions() -> dict:
    return {'product': product_version(), 'python': sys.version, 'platform': platform.platform(), 'versions': {p: _version(p) for p in PACKAGES}}
