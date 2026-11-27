"""Which storage backend is active (SQLite or Azure SQL) and the Azure SQL connection data, kept in a JSON file
inside the data folder: the database to connect to has to be known *before* any row can be read, so this cannot
live in a table. The Azure SQL password never goes into the file: it lives in the secret store, under a fixed
name."""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

from feid_quality.platform.secrets import envelope

SQLITE = 'sqlite'
AZURE_SQL = 'azure_sql'
BACKENDS = (SQLITE, AZURE_SQL)
CONFIG_FILE = 'storage_config.json'
AZURE_SQL_SECRET_NAME = 'azure_sql_password'


class StorageConfig:
    """`folder` is resolved on every call (the v1 swaps its data folder in tests); `backend_env` always wins over
    the saved file, so containers and CI that set it keep working."""

    def __init__(self, folder: Callable[[], Path], *, read_secret: Callable[[str], str | None],
                 write_secret: Callable[[str, str], None], backend_env: str, export_format: str) -> None:
        self._folder = folder
        self._read_secret = read_secret
        self._write_secret = write_secret
        self.backend_env = backend_env
        self.export_format = export_format

    def _path(self) -> Path:
        return Path(self._folder()) / CONFIG_FILE

    def load(self) -> dict:
        """{'backend', 'server', 'database', 'user', 'port', 'secret'}; the Azure SQL fields are missing until a
        configuration is saved, and anything unreadable falls back to SQLite."""
        path = self._path()
        if not path.is_file():
            return {'backend': SQLITE}
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            return {'backend': SQLITE}
        if not isinstance(data, dict) or data.get('backend') not in BACKENDS:
            return {'backend': SQLITE}
        return data

    def save(self, config: dict) -> None:
        """Never a password: that goes to the secret store first."""
        if config.get('backend') not in BACKENDS:
            raise ValueError('Backend inválido')
        if 'password' in config:
            raise ValueError('La contraseña no se guarda en este archivo — usa el almacén de secretos primero')
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding='utf-8')

    def active_backend(self) -> str:
        env = os.environ.get(self.backend_env, '').strip().lower()
        if env:
            return AZURE_SQL if env == AZURE_SQL else SQLITE
        return self.load().get('backend', SQLITE)

    def azure_sql_connection(self) -> dict | None:
        """server/database/user/port plus the password from the secret store; None until both exist."""
        cfg = self.load()
        if 'server' not in cfg:
            return None
        password = self._read_secret(cfg.get('secret', AZURE_SQL_SECRET_NAME))
        if not password:
            return None
        return {'server': cfg['server'], 'database': cfg['database'], 'user': cfg['user'],
                'port': cfg.get('port', 1433), 'password': password}

    def set_azure_sql(self, server: str, database: str, user: str, password: str, port: int = 1433,
                      activate: bool = False) -> None:
        """Saves the connection (password to the secret store); without `activate` the current backend stays."""
        self._write_secret(AZURE_SQL_SECRET_NAME, password)
        current = self.load()
        self.save({'backend': AZURE_SQL if activate else current.get('backend', SQLITE),
                   'server': server, 'database': database, 'user': user, 'port': port,
                   'secret': AZURE_SQL_SECRET_NAME})

    def set_active(self, backend: str) -> None:
        """Changes only the active backend; the Azure SQL connection data survives."""
        if backend not in BACKENDS:
            raise ValueError('Backend inválido')
        current = self.load()
        if backend == AZURE_SQL and 'server' not in current:
            raise ValueError('Todavía no hay una configuración de Azure SQL guardada')
        current['backend'] = backend
        self.save(current)

    def export_sealed(self, passphrase: str) -> bytes:
        connection = self.azure_sql_connection()
        if connection is None:
            if 'server' not in self.load():
                raise ValueError('Todavía no hay una configuración de Azure SQL para exportar')
            raise ValueError('Falta la contraseña guardada en el llavero')
        return envelope.seal(connection, passphrase, format=self.export_format)

    def import_sealed(self, data: bytes | str, passphrase: str) -> dict:
        """Saves the connection without activating it: activating is a separate, confirmed step."""
        payload = envelope.unseal(data, passphrase, format=self.export_format)
        self.set_azure_sql(payload['server'], payload['database'], payload['user'], payload['password'],
                           port=payload.get('port', 1433), activate=False)
        return {'server': payload['server'], 'database': payload['database'], 'user': payload['user'],
                'port': payload.get('port', 1433)}
