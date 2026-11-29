"""Obtaining an environment's token (CR-7): an HTTP request or a local command configured in its authentication
(`auth.refresh`), whose result goes into the secret the authentication uses. Whether it is due: missing token, or
at/past its known expiry. It never writes an empty or partial token."""
from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Protocol

from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

from ..domain.json_paths import extract_path
from ..domain.urls import validate_base_url
from ..domain.variables import find_unresolved, substitute

EXPIRY_MARGIN = dt.timedelta(seconds=30)


class TokenPorts(Protocol):
    def read_secret(self, name: str) -> str | None: ...

    def write_secret(self, name: str, value: str) -> None: ...

    def request(self, method: str, url: str, *, headers: dict, body, timeout: float) -> tuple[int, str, object]:
        """(status, text, parsed JSON or None); raises ConnectionError when the endpoint cannot be reached."""

    def run_command(self, command: str, *, timeout: float) -> tuple[int, str, str]:
        """(exit code, stdout, stderr); raises TimeoutError."""


@dataclasses.dataclass(frozen=True)
class Refreshed:
    token: str
    auth: dict      # the authentication with when the token was obtained and, if known, when it expires


def _secret_name(auth: dict) -> str:
    return (auth.get('secret') or auth.get('env_var') or '').strip()


def needs_refresh(auth: dict, read_secret, now: dt.datetime) -> bool:
    """True when a refresh is configured (and enabled) and the token is missing or at/past its known expiry. With no
    known expiry a present token is trusted; refreshing it is then only reactive (on a 401)."""
    refresh = (auth or {}).get('refresh')
    if not refresh or not refresh.get('enabled', True):
        return False
    name = _secret_name(auth)
    if not (name and read_secret(name)):
        return True
    expires_at = auth.get('token_expires_at')
    if not expires_at:
        return False
    try:
        return now >= dt.datetime.fromisoformat(expires_at) - EXPIRY_MARGIN
    except ValueError:
        return False


def _from_command(refresh: dict, ports: TokenPorts) -> tuple[str, float | None]:
    command = (refresh.get('command') or '').strip()
    if not command:
        raise InvalidValue('Falta el comando para actualizar el token.')
    try:
        code, out, err = ports.run_command(command, timeout=refresh.get('timeout', 30))
    except TimeoutError:
        raise PreconditionFailed('El comando de actualización de token tardó demasiado (se agotó el tiempo).')
    if code != 0:
        raise PreconditionFailed(f'El comando de actualización terminó con error ({code}): '
                                 f'{(err or out or "").strip()[:300]}')
    return out.strip(), None


def _from_http(refresh: dict, variables: dict, ports: TokenPorts) -> tuple[object, float | None]:
    resolve = ports.read_secret
    url = substitute(refresh.get('url', ''), variables, set(), resolve)
    headers = substitute(refresh.get('headers') or {}, variables, set(), resolve)
    body = substitute(refresh.get('body'), variables, set(), resolve)
    missing = find_unresolved(url, headers, body)
    if missing:
        raise PreconditionFailed('Variables sin resolver en la actualización de token: ' + ', '.join(missing))
    try:
        validate_base_url(url)
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc
    try:
        status, text, payload = ports.request(refresh.get('method', 'POST'), url, headers=headers, body=body,
                                              timeout=refresh.get('timeout', 20))
    except ConnectionError as exc:
        raise PreconditionFailed(f'No se pudo contactar el endpoint de actualización de token: {exc}')
    if status >= 400:
        raise PreconditionFailed(f'La actualización de token respondió {status}: {text[:300]}')
    if payload is None:
        raise PreconditionFailed('La respuesta de actualización de token no es JSON.')
    path = refresh.get('token_path', '$.access_token')
    try:
        token = extract_path(payload, path)
    except Exception:
        raise PreconditionFailed(f'No se pudo extraer el token con la ruta «{path}».')
    expires_in = None
    if refresh.get('expires_path'):
        try:
            expires_in = float(extract_path(payload, refresh['expires_path']))
        except Exception:
            expires_in = None
    return token, expires_in


def refresh(auth: dict, variables: dict, ports: TokenPorts, now: dt.datetime, *,
            config: dict | None = None) -> Refreshed:
    """Obtains the token and stores it in its target secret. `config`: a refresh configuration to try instead of
    the stored one (the screen's «Obtener ahora» before saving); the stored one stays as it was."""
    refresh_config = config if config is not None else (auth or {}).get('refresh')
    if not refresh_config:
        raise PreconditionFailed('Este ambiente no tiene configurada una actualización automática de token.')
    target = (refresh_config.get('target_secret') or '').strip() or _secret_name(auth or {})
    if not target:
        raise PreconditionFailed('No hay un secreto de destino para guardar el token actualizado.')
    if refresh_config.get('mode', 'http') == 'command':
        token, expires_in = _from_command(refresh_config, ports)
    else:
        token, expires_in = _from_http(refresh_config, variables, ports)
    if not isinstance(token, str) or not token.strip():
        raise PreconditionFailed('La actualización de token no devolvió un texto válido.')
    token = token.strip()
    ports.write_secret(target, token)
    updated = dict(auth or {}, token_refreshed_at=now.isoformat())
    if expires_in is not None:
        updated['token_expires_at'] = (now + dt.timedelta(seconds=expires_in)).isoformat()
    else:
        updated.pop('token_expires_at', None)
    return Refreshed(token=token, auth=updated)
