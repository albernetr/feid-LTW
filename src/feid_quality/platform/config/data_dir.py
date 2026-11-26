"""Where runtime data lives (database, evidence, logs, reports): never inside the source tree
(docs/architecture/persistence-model.md section 8)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_FOLDER = 'FEID Quality'
HOME_ENV = 'FEID_QUALITY_HOME'
PORTABLE_ENV = 'FEID_QUALITY_PORTABLE'


def resolve_data_dir(*, override_env: str | None = None, portable_dir: Path | None = None,
                     fallback: Path) -> Path:
    """Generic resolution order: explicit override (environment variable) > portable folder if it is writable >
    fallback. Both FEID Quality and the v1 resolve their folder with this same rule, each with its own values."""
    if override_env:
        override = os.environ.get(override_env)
        if override:
            return Path(override)
    if portable_dir is not None and _writable(portable_dir.parent):  # the folder that holds (or will hold) it
        return portable_dir
    return fallback


def user_data_dir(app_folder: str = APP_FOLDER) -> Path:
    """Per-user data folder of the operating system."""
    if sys.platform.startswith('win'):
        base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
        return Path(base) / app_folder
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / app_folder
    base = os.environ.get('XDG_DATA_HOME') or str(Path.home() / '.local' / 'share')
    return Path(base) / app_folder.lower().replace(' ', '-')


def executable_dir() -> Path | None:
    """Folder of the frozen executable, or None when running from source."""
    return Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else None


def feid_quality_data_dir() -> Path:
    """FEID Quality: FEID_QUALITY_HOME, or <executable>/data in portable mode (FEID_QUALITY_PORTABLE=1 or a
    frozen executable with a writable folder), otherwise the user data folder."""
    portable = None
    exe = executable_dir()
    if os.environ.get(PORTABLE_ENV) == '1' or exe is not None:
        portable = (exe or Path.cwd()) / 'data'
    return resolve_data_dir(override_env=HOME_ENV, portable_dir=portable, fallback=user_data_dir())


def _writable(path: Path) -> bool:
    return path.exists() and os.access(path, os.W_OK)
