"""Which storage backend is active (SQLite or Azure SQL) and the Azure SQL connection, kept in a JSON file inside the
data folder: the database to connect to has to be known *before* any row can be read, so this cannot live in a table.
The password never goes into the file: it lives in the secret store, under a fixed name. The environment (containers,
CI) always wins over what was saved."""
from __future__ import annotations

import dataclasses
import json
import os
from collections.abc import Callable
from pathlib import Path

SQLITE = 'sqlite'
AZURE_SQL = 'azure_sql'
BACKENDS = (SQLITE, AZURE_SQL)
CONFIG_FILE = 'storage_config.json'
AZURE_SQL_SECRET_NAME = 'azure_sql_password'
BACKEND_VARIABLE = 'LTW_BACKEND'
CONNECTION_VARIABLES = {'server': 'LTW_AZURE_SQL_SERVER', 'database': 'LTW_AZURE_SQL_DATABASE', 'user': 'LTW_AZURE_SQL_USER',
                        'password': 'LTW_AZURE_SQL_PASSWORD'}
PORT_VARIABLE = 'LTW_AZURE_SQL_PORT'
DEFAULT_PORT = 1433
REQUIRED = ('server', 'database', 'user')


@dataclasses.dataclass(frozen=True)
class AzureSqlConnection:
    server: str
    database: str
    user: str
    port: int = DEFAULT_PORT
    password: str | None = dataclasses.field(default=None, repr=False)

    def same_place(self, other: 'AzureSqlConnection | None') -> bool:
        return other is not None and (self.server, self.database, self.user, self.port) == \
            (other.server, other.database, other.user, other.port)


class StorageConfig:
    """`folder` is asked every time: the data folder can change while running (a throwaway run)."""

    def __init__(self, folder: Callable[[], Path], read_secret: Callable[[str], str | None]) -> None:
        self._folder = folder
        self._read_secret = read_secret

    def _path(self) -> Path:
        return Path(self._folder()) / CONFIG_FILE

    def _load(self) -> dict:
        """Anything unreadable is SQLite."""
        try:
            data = json.loads(self._path().read_text(encoding='utf-8'))
        except (ValueError, OSError):
            data = None
        return data if isinstance(data, dict) and data.get('backend') in BACKENDS else {'backend': SQLITE}

    def _save(self, config: dict) -> None:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding='utf-8')

    @property
    def fixed_by_environment(self) -> bool:
        return bool(os.environ.get(BACKEND_VARIABLE, '').strip())

    def active_backend(self) -> str:
        named = os.environ.get(BACKEND_VARIABLE, '').strip().lower()
        if named:
            return AZURE_SQL if named == AZURE_SQL else SQLITE
        return self._load()['backend']

    @property
    def connection_from_environment(self) -> bool:
        return any(os.environ.get(v, '').strip() for v in CONNECTION_VARIABLES.values())

    def connection(self) -> AzureSqlConnection | None:
        """What there is of the Azure SQL connection, its password included if it is known."""
        if self.connection_from_environment:
            values = {k: os.environ.get(v, '') for k, v in CONNECTION_VARIABLES.items()}
            port = os.environ.get(PORT_VARIABLE, '').strip()
            return AzureSqlConnection(**{k: values[k].strip() for k in REQUIRED}, password=values['password'] or None,
                                      port=int(port) if port.isdigit() else DEFAULT_PORT)
        saved = self._load()
        if not all(isinstance(saved.get(k), str) and saved[k] for k in REQUIRED):
            return None
        return AzureSqlConnection(**{k: saved[k] for k in REQUIRED}, port=saved.get('port') or DEFAULT_PORT,
                                  password=self._read_secret(AZURE_SQL_SECRET_NAME) or None)

    def missing(self) -> str | None:
        """Why the Azure SQL connection cannot be used, if it cannot."""
        found = self.connection()
        if found is None:
            return 'Todavía no hay una conexión de Azure SQL guardada'
        lacking = [name for name in (*REQUIRED, 'password') if not getattr(found, name)]
        if not lacking:
            return None
        if self.connection_from_environment:
            return 'Faltan variables de entorno para Azure SQL: ' + ', '.join(CONNECTION_VARIABLES[n] for n in lacking)
        return 'Falta la contraseña de Azure SQL en el almacén de credenciales de este equipo'

    def save_connection(self, connection: AzureSqlConnection) -> None:
        """Without its password, which goes to the secret store; which backend is active does not change."""
        self._save({'backend': self._load()['backend'], 'server': connection.server, 'database': connection.database,
                    'user': connection.user, 'port': connection.port})

    def set_active(self, backend: str) -> None:
        """The Azure SQL connection stays, whatever is active."""
        if backend not in BACKENDS:
            raise ValueError('Backend inválido')
        if backend == AZURE_SQL and self.missing():
            raise ValueError(self.missing())
        self._save({**self._load(), 'backend': backend})
