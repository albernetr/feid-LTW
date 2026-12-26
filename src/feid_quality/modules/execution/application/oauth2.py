"""OAuth 2.0 tokens for a request (WB-6): client credentials and password grants. A token is obtained when a request
needs it and kept only in memory, until shortly before it expires or until the service refuses it (401); it is
never written anywhere. Authorization code, which needs a browser, comes later."""
from __future__ import annotations

import base64
import datetime as dt
import threading
from collections.abc import Callable

MARGIN = dt.timedelta(seconds=30)
# (status, text, parsed JSON or None); raises ConnectionError when the endpoint cannot be reached
PostForm = Callable[..., tuple[int, str, object]]


class OAuth2Error(ValueError):
    pass


class OAuth2Tokens:
    """`resolved`: the authentication with its {{variables}} and secrets already in place — token_url, client_id,
    client_secret (value), username, password (value), scope, grant, client_auth."""

    def __init__(self, post_form: PostForm, now: Callable[[], dt.datetime] | None = None) -> None:
        self._post = post_form
        self._now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self._cache: dict[tuple, tuple[str, dt.datetime | None]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(resolved: dict) -> tuple:
        return tuple(resolved.get(k, '') for k in ('token_url', 'grant', 'client_id', 'client_secret', 'username',
                                                   'password', 'scope', 'client_auth'))

    def token(self, resolved: dict, fresh: bool = False) -> str:
        key = self._key(resolved)
        with self._lock:
            found = self._cache.get(key)
            if found and not fresh and (found[1] is None or self._now() < found[1] - MARGIN):
                return found[0]
        token, expires_at = self._obtain(resolved)
        with self._lock:
            self._cache[key] = (token, expires_at)
        return token

    def forget(self) -> None:
        with self._lock:
            self._cache.clear()

    def _obtain(self, resolved: dict) -> tuple[str, dt.datetime | None]:
        grant = resolved.get('grant') or 'client_credentials'
        data = {'grant_type': grant}
        if grant == 'password':
            data.update(username=resolved.get('username', ''), password=resolved.get('password', ''))
        if resolved.get('scope'):
            data['scope'] = resolved['scope']
        headers = {'Accept': 'application/json'}
        client_id, client_secret = resolved.get('client_id', ''), resolved.get('client_secret', '')
        if resolved.get('client_auth') == 'header':
            pair = f'{client_id}:{client_secret}'.encode('utf-8')
            headers['Authorization'] = 'Basic ' + base64.b64encode(pair).decode('ascii')
        else:
            data['client_id'] = client_id
            if client_secret:
                data['client_secret'] = client_secret
        try:
            status, text, payload = self._post(resolved['token_url'], data=data, headers=headers,
                                               timeout=resolved.get('timeout', 20))
        except ConnectionError as exc:
            raise OAuth2Error(f'OAuth 2.0: no se pudo contactar la URL del token: {exc}') from exc
        if status >= 400:
            raise OAuth2Error(f'OAuth 2.0: la URL del token respondió {status}: {text[:300]}')
        token = payload.get('access_token') if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token.strip():
            raise OAuth2Error('OAuth 2.0: la respuesta no trae access_token')
        expires_at = None
        try:
            expires_at = self._now() + dt.timedelta(seconds=float(payload['expires_in']))
        except (KeyError, TypeError, ValueError):
            pass
        return token.strip(), expires_at
