"""Where the database lives (persistence-model.md section 8). While the v1 coexists, the new database sits next to
the v1 one, in the same folder and on the same backend the person chose, so data shared by a team stays shared
(E4.0, option A)."""
from __future__ import annotations

import os
from pathlib import Path

from feid_quality.platform.persistence.engine import DATABASE_FILE, sqlite_url
from feid_quality.platform.persistence.storage_config import AZURE_SQL, SQLITE


class UnsupportedBackend(RuntimeError):
    """The chosen backend is not available for the new database yet."""


def on_network_drive(path: Path | str) -> bool:
    """True for UNC paths and mapped network drives: SQLite's WAL mode is unsafe there."""
    text = str(path)
    if text.startswith('\\\\'):
        return True
    if os.name == 'nt':
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(text)[0] + '\\') == 4  # DRIVE_REMOTE
        except Exception:
            return False
    return False


def journal_mode(path: Path | str) -> str:
    return 'DELETE' if on_network_drive(path) else 'WAL'


def database_url(folder: Path, backend: str = SQLITE) -> str:
    if backend == SQLITE:
        return sqlite_url(Path(folder) / DATABASE_FILE)
    if backend == AZURE_SQL:
        raise UnsupportedBackend('La base nueva todavía no funciona sobre Azure SQL: falta la prueba técnica Q-020.')
    raise UnsupportedBackend(f'Backend desconocido: {backend}')
