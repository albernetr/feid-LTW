"""Where the database lives (persistence-model.md section 8): a file of the data folder, or the Azure SQL database a
team shares."""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import URL

from feid_quality.platform.persistence.engine import DATABASE_FILE, sqlite_url
from feid_quality.platform.persistence.mssql_pytds import DRIVER
from feid_quality.platform.persistence.storage_config import AzureSqlConnection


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


def local_url(folder: Path) -> str:
    return sqlite_url(Path(folder) / DATABASE_FILE)


def azure_sql_url(c: AzureSqlConnection) -> URL:
    return URL.create(DRIVER, username=c.user, password=c.password, host=c.server, port=c.port, database=c.database)
