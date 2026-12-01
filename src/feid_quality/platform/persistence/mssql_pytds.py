"""Azure SQL / SQL Server for SQLAlchemy over `python-tds` (Q-020): a driver in pure Python, so nothing is installed on
a closed machine. `mssql+pytds://` is registered on import."""
from __future__ import annotations

import os
import re

from sqlalchemy.dialects import registry
from sqlalchemy.dialects.mssql.base import MSDialect, MSTypeCompiler

DRIVER = 'mssql+pytds'
LOGIN_TIMEOUT_S, TIMEOUT_S = 15, 30
_VERSION = re.compile(r'(\d+)\.(\d+)\.(\d+)\.(\d+)')


class _Types(MSTypeCompiler):
    def visit_DATETIME(self, type_, **kw):
        return 'DATETIME2'      # DATETIME rounds to 3 ms; moments are kept to the microsecond, as on SQLite


class PytdsDialect(MSDialect):
    driver = 'pytds'
    supports_statement_cache = True
    supports_sane_rowcount = True
    supports_sane_multi_rowcount = False
    type_compiler_cls = _Types

    @classmethod
    def import_dbapi(cls):
        import pytds
        return pytds

    def create_connect_args(self, url):
        """Always encrypted: the server's certificate is checked against `SSL_CERT_FILE` or the roots of certifi."""
        import certifi
        return [], {'server': url.host, 'port': url.port or 1433, 'database': url.database, 'user': url.username,
                    'password': url.password, 'cafile': os.environ.get('SSL_CERT_FILE') or certifi.where(),
                    'login_timeout': LOGIN_TIMEOUT_S, 'timeout': TIMEOUT_S}

    def _get_server_version_info(self, connection):
        found = _VERSION.search(str(connection.exec_driver_sql("SELECT CAST(SERVERPROPERTY('ProductVersion') AS NVARCHAR(64))")
                                    .scalar()))
        return tuple(int(x) for x in found.groups()) if found else None

    def set_isolation_level(self, dbapi_connection, level):
        dbapi_connection.autocommit = level == 'AUTOCOMMIT'
        if level != 'AUTOCOMMIT':
            super().set_isolation_level(dbapi_connection, level)

    def get_isolation_level_values(self, dbapi_connection):
        return [*super().get_isolation_level_values(dbapi_connection), 'AUTOCOMMIT']

    def is_disconnect(self, e, connection, cursor):
        dbapi = self.loaded_dbapi
        return isinstance(e, (dbapi.ClosedConnectionError, ConnectionError, TimeoutError)) or 'closed' in str(e).lower()


def explain(exc: BaseException) -> str | None:
    """Why the database could not be used, for a person; None when it is not about reaching it or signing in."""
    import pytds
    from OpenSSL import SSL
    from sqlalchemy.exc import DBAPIError
    chain, current = [], exc
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or current.__context__
    if not any(isinstance(e, (DBAPIError, pytds.Error, SSL.Error, OSError)) for e in chain):
        return None
    said = (e.args[0] if isinstance(e, pytds.Error) and e.args and isinstance(e.args[0], str) else str(e)
            for e in reversed(chain) if not isinstance(e, DBAPIError))
    detail = next((s for s in said if s), type(exc).__name__)
    known = next((message for pattern, message in _REASONS if any(re.search(pattern, str(e), re.I) for e in chain)), None)
    if known is None and any(isinstance(e, OSError) for e in chain):
        known = 'No se pudo llegar al servidor: revisa su nombre, el puerto y la red'
    if known is None and any(isinstance(e, SSL.Error) for e in chain):
        known = 'El certificado del servidor no se pudo comprobar'
    return f'{known} ({detail.strip()[:300]})' if known else f'La base de datos respondió con un error: {detail.strip()[:400]}'


_REASONS = (
    (r'is not allowed to access the server', 'El firewall del servidor no deja entrar a este equipo'),
    (r'Deny Public Network Access', 'El servidor tiene desactivado el acceso público'),
    (r'Cannot open database', 'Esa base de datos no existe o el usuario no puede entrar en ella'),
    (r'Login failed', 'El servidor rechazó el usuario o la contraseña'),
    (r'certificate verify failed|host name', 'El certificado del servidor no se pudo comprobar'),
)

registry.register('mssql.pytds', __name__, 'PytdsDialect')
