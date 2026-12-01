"""Where an installation keeps its data (docs/architecture/persistence-model.md section 8): `FEID_QUALITY_HOME`; a `data`
folder next to the program, which makes it portable; or the per-user folder of the operating system."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_FOLDER = 'FEID Quality'
HOME_ENV = 'FEID_QUALITY_HOME'
PORTABLE_ENV = 'FEID_QUALITY_PORTABLE'      # 1: the folder next to the program, made if it is not there
PORTABLE_FOLDER = 'data'


def user_data_dir(app_folder: str = APP_FOLDER) -> Path:
    """Per-user data folder of the operating system."""
    if sys.platform.startswith('win'):
        base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
        return Path(base) / app_folder
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / app_folder
    base = os.environ.get('XDG_DATA_HOME') or str(Path.home() / '.local' / 'share')
    return Path(base) / app_folder.lower().replace(' ', '-')


def program_dir() -> Path:
    """The folder of the executable, or the one that holds `src/` when running from source."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[4]


def feid_quality_data_dir() -> Path:
    override = os.environ.get(HOME_ENV, '').strip()
    if override:
        return Path(override)
    portable = program_dir() / PORTABLE_FOLDER
    if os.access(portable, os.W_OK) or (os.environ.get(PORTABLE_ENV) == '1' and os.access(program_dir(), os.W_OK)):
        return portable
    return user_data_dir()
