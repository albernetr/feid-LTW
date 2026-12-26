"""How a request authenticates (`AuthSpec`, WB-6): one shape for an environment and for a request, so both are
configured, stored and sent the same way. It holds only NAMES of secrets, never their values.

    {'type': 'inherit'}                                   a request: the one of its environment (the default)
    {'type': 'none'}
    {'type': 'bearer', 'secret' | 'env_var', 'refresh'?}  Authorization: Bearer <token>; an environment may obtain it
    {'type': 'api_key', 'secret' | 'env_var', 'header', 'in': 'header' | 'query'}
    {'type': 'basic', 'username', 'secret'}               the secret holds the password
    {'type': 'oauth2', 'grant': 'client_credentials' | 'password', 'token_url', 'client_id', 'client_secret',
     'username', 'secret', 'scope', 'client_auth': 'body' | 'header'}
                                                          client_secret and secret are names; the token is obtained
                                                          when needed and kept only in memory

Texts that are not names (username, token_url, client_id, scope) may hold {{variables}}."""
from __future__ import annotations

from .errors import InvalidValue

AUTH_TYPES = ('inherit', 'none', 'bearer', 'api_key', 'basic', 'oauth2')
AUTH_LABELS = {'inherit': 'Heredar del ambiente', 'none': 'Sin autenticación', 'bearer': 'Bearer token',
               'api_key': 'API Key', 'basic': 'Basic', 'oauth2': 'OAuth 2.0'}
GRANTS = ('client_credentials', 'password')
DEFAULT_HEADER = 'X-API-Key'

_TEXTS = {
    'bearer': ('secret', 'env_var'),
    'api_key': ('secret', 'env_var', 'header', 'in'),
    'basic': ('username', 'secret'),
    'oauth2': ('grant', 'token_url', 'client_id', 'client_secret', 'username', 'secret', 'scope', 'client_auth'),
}
# what an environment learns of its own token and keeps with its authentication
_KEPT = ('refresh', 'token_refreshed_at', 'token_expires_at')


def clean_auth(auth: dict | None, *, inheritable: bool) -> dict:
    """The authentication as it is kept: only what its type uses, trimmed, and checked. `inheritable`: a request
    (it may take its environment's); an environment may not."""
    auth = auth if isinstance(auth, dict) else {}
    kind = str(auth.get('type') or ('inherit' if inheritable else 'none'))
    if kind not in AUTH_TYPES or (kind == 'inherit' and not inheritable):
        raise InvalidValue(f'Autenticación no admitida: {kind}')
    if kind in ('inherit', 'none'):
        return {'type': kind}
    found = {'type': kind, **{k: str(auth.get(k) or '').strip() for k in _TEXTS[kind]}}
    if kind in ('bearer', 'api_key') and not (found['secret'] or found['env_var']):
        raise InvalidValue('Elige un secreto o indica una variable de entorno')
    if kind == 'api_key':
        found['header'] = found['header'] or DEFAULT_HEADER
        found['in'] = found['in'] or 'header'
        if found['in'] not in ('header', 'query'):
            raise InvalidValue('Una API Key va en un header o en la query')
    if kind == 'basic':
        if not found['username']:
            raise InvalidValue('Basic: falta el usuario')
        if not found['secret']:
            raise InvalidValue('Basic: elige el secreto con la contraseña')
    if kind == 'oauth2':
        found['grant'] = found['grant'] or 'client_credentials'
        found['client_auth'] = found['client_auth'] or 'body'
        if found['grant'] not in GRANTS:
            raise InvalidValue(f'OAuth 2.0: grant no admitido: {found["grant"]}')
        if found['client_auth'] not in ('body', 'header'):
            raise InvalidValue('OAuth 2.0: las credenciales del cliente van en el body o en un header Basic')
        if not found['token_url'].startswith(('http://', 'https://', '{{')):
            raise InvalidValue('OAuth 2.0: la URL del token debe empezar con http:// o https://')
        if not found['client_id']:
            raise InvalidValue('OAuth 2.0: falta el client_id')
        if found['grant'] == 'password' and not (found['username'] and found['secret']):
            raise InvalidValue('OAuth 2.0 (password): faltan el usuario y el secreto con la contraseña')
    found = {k: v for k, v in found.items() if v}
    if kind in ('bearer', 'api_key'):
        found.update({k: auth[k] for k in _KEPT if auth.get(k)})
    return found


def describe(auth: dict | None) -> str:
    """One line a person reads: which one, without values."""
    auth = auth or {}
    kind = auth.get('type') or 'none'
    label = AUTH_LABELS.get(kind, kind)
    if kind == 'api_key' and auth.get('in') == 'query':
        return f'{label} en la query ({auth.get("header")})'
    if kind == 'oauth2':
        return f'{label} ({"password" if auth.get("grant") == "password" else "client credentials"})'
    return label
