"""Where this installation keeps its local files that are not in the database: the scheduler's lock and the live
browser profiles. Whoever builds the runtime says where (`configure`), once."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

_provider: Callable[[], Path] | None = None


def configure(provider: Callable[[], Path]) -> None:
    global _provider
    _provider = provider


def folder() -> Path:
    if _provider is None:
        raise RuntimeError('La carpeta de datos de la instalación no está configurada (execution.configure_data_folder)')
    return Path(_provider())
