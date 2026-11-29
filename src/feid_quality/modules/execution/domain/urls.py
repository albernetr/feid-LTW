"""Base URLs and hosts of an environment (CR-7), moved from the v1 `core` as they were: normalize, validate and split."""
from __future__ import annotations

import copy
import ipaddress
import json
import re
from urllib.parse import urljoin, urlparse, urlunparse


def normalize_url(value, scheme='https'):
    """'google.com/x' -> 'https://google.com/x'. Values that already carry http(s):// are returned untouched."""
    value = (value or '').strip()
    if not value or '://' in value:
        return value
    if scheme not in ('http', 'https'):
        raise ValueError('Protocolo inválido (http o https)')
    return f'{scheme}://{value.lstrip("/")}'


def validate_base_url(url, required=True):
    """Same rule as split_url (http/https, hostname, no embedded user:pass) without discarding the path/query."""
    value = (url or '').strip()
    if not value:
        if required:
            raise ValueError('URL base inválida (use http:// o https:// sin usuario/clave)')
        return value
    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('URL base inválida (use http:// o https:// sin usuario/clave)')
    return value


def validate_hostname(value):
    """A bare hostname (no scheme, no path, no port needed) for `environments.trusted_hosts` — un host de SSO
    al que un Caso UI puede navegar además de la URL base (ver automation.execute_ui)."""
    value = (value or '').strip()
    if not value or '/' in value or ' ' in value or urlparse('http://' + value).hostname != value.lower():
        raise ValueError(f'«{value}» no es un host válido (sin http://, sin ruta — solo el dominio, p. ej. auth.miempresa.com)')
    return value.lower()


def split_url(url):
    """'https://h:8443/a/b?x=1' -> ('https://h:8443', '/a/b?x=1'); raises ValueError on invalid URLs."""
    parsed = urlparse((url or '').strip())
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('URL inválida (use http:// o https:// sin usuario/clave)')
    path = parsed.path or '/'
    return f'{parsed.scheme}://{parsed.netloc}', path + (f'?{parsed.query}' if parsed.query else '')
