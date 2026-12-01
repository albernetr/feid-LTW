"""`run.py --check-storage` and `--prepare-storage`: the database of the installation, without opening it."""
from __future__ import annotations

import sys

from feid_quality.platform.persistence.storage_config import AZURE_SQL
from feid_quality.shared_kernel.errors import DomainError


def main(args: list[str], storage) -> int:
    config = storage.config
    try:
        if '--prepare-storage' in args:
            return _prepare(args, storage)
        if config.active_backend() != AZURE_SQL:
            print('Backend: SQLite (local).')
            return 0
        print('Backend: Azure SQL. Probando conexión…')
        if config.missing():
            print(f'No se pudo conectar: {config.missing()}', file=sys.stderr)
            return 1
        storage.check(config.connection())
        print('Conexión correcta.')
        return 0
    except DomainError as exc:
        print(f'No se pudo: {exc.message}', file=sys.stderr)
        return 1


def _prepare(args: list[str], storage) -> int:
    if storage.config.missing():
        print(storage.config.missing(), file=sys.stderr)
        return 1
    found = storage.config.connection()
    if '--yes' not in args:
        print(f'Esto crea o actualiza las tablas de «{found.database}» en «{found.server}» para esta versión; el resto del '
              'equipo tendrá que actualizar la aplicación.\nVuelve a ejecutar con --prepare-storage --yes para confirmar.',
              file=sys.stderr)
        return 2
    changed = storage.prepare(found, only_empty=False)
    print('Base de datos preparada.' if changed else 'La base de datos ya estaba lista.')
    return 0
