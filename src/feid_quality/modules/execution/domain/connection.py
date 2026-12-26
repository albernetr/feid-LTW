"""How an environment's requests reach their service (WB-16): a client certificate (mTLS) and a proxy. Only NAMES of
secrets are kept: the certificate's secret holds the path to its file (.pem, .pfx or .p12) or the PEM itself (from an
environment variable, or a store without a size limit), the key's and the passwords' theirs."""
from __future__ import annotations

from urllib.parse import urlsplit

from feid_quality.shared_kernel.errors import InvalidValue

FIELDS = ('client_cert', 'client_key', 'client_cert_password', 'proxy_url', 'proxy_username', 'proxy_password')


def clean_connection(values: dict | None) -> dict:
    """What is kept: only what is filled in, checked."""
    found = {k: str((values or {}).get(k) or '').strip() for k in FIELDS}
    found = {k: v for k, v in found.items() if v}
    if (found.get('client_key') or found.get('client_cert_password')) and not found.get('client_cert'):
        raise InvalidValue('Elige el secreto del certificado de cliente')
    if found.get('proxy_url'):
        parts = urlsplit(found['proxy_url'])
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            raise InvalidValue('El proxy debe ser una URL http:// o https:// (con su puerto)')
        if parts.username or parts.password:
            raise InvalidValue('El usuario y la contraseña del proxy van en sus campos (la contraseña, como secreto)')
    elif found.get('proxy_username') or found.get('proxy_password'):
        raise InvalidValue('Escribe la URL del proxy')
    return found


def describe_connection(connection: dict | None) -> dict:
    """What the history says of it, without any value: whether a client certificate went, and through which proxy."""
    connection = connection or {}
    out = {}
    if connection.get('client_cert'):
        out['client_certificate'] = True
    if connection.get('proxy_url'):
        parts = urlsplit(connection['proxy_url'])
        out['proxy'] = f'{parts.scheme}://{parts.hostname}' + (f':{parts.port}' if parts.port else '')
    return out
