"""What both tracker clients share: their error and the HTTP call with readable failures."""
from __future__ import annotations

import httpx

from feid_quality.platform.http.client import http_client

TIMEOUT = 30.0
SEVERITY_ORDER = ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')


class TrackerError(Exception):
    """A failure talking to the tracker, with a message meant for a person."""


def call(method: str, url: str, *, label: str, expected=(200, 201, 204), **kwargs) -> httpx.Response:
    try:
        with http_client(timeout=TIMEOUT) as client:
            response = client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise TrackerError(f'{label}: no se pudo conectar ({type(exc).__name__}: {exc})') from exc
    if response.status_code not in expected:
        detail = response.text[:300].replace('\n', ' ')
        if response.status_code in (401, 403):
            raise TrackerError(f'{label}: el gestor rechazó las credenciales ({response.status_code}). Revisa el '
                               'token o PAT y sus permisos')
        raise TrackerError(f'{label}: respondió {response.status_code}: {detail}')
    return response
