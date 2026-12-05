"""What a person configures of an environment (CR-7) and its rules: where it answers, what it serves, how its tests
authenticate, how its token is obtained and how the browser tests start signed in. `configuration` turns it into
the fields of an `Environment`, keeping whatever the record carries that is not configured here."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.auth import clean_auth
from feid_quality.shared_kernel.errors import InvalidValue

from .connection import clean_connection
from .environment import Environment
from .urls import validate_base_url, validate_hostname

DEFAULT_HEADER = 'X-API-Key'
DEFAULT_TOKEN_PATH = '$.access_token'
DEFAULT_LIVE_PORT = 9222      # the live browser (Chromium's remote debugging)
DEFAULT_BRIDGE_PORT = 8931    # the Playwright MCP bridge
SESSION_SAVED_AT = 'ui_session_saved_at'


@dataclasses.dataclass(frozen=True)
class TokenSource:
    """How the token (or the key) is obtained: an HTTP request or a command of this machine."""
    mode: str = 'http'
    method: str = 'POST'
    url: str = ''
    headers: dict = dataclasses.field(default_factory=dict)
    body: object = None
    token_path: str = DEFAULT_TOKEN_PATH
    expires_path: str = ''
    command: str = ''
    timeout: float | None = None
    target_secret: str = ''
    enabled: bool = True       # also on its own: when it is missing, expires or the service answers 401


@dataclasses.dataclass(frozen=True)
class EnvironmentConfiguration:
    name: str
    base_url: str = ''
    ui_base_url: str = ''
    trusted_hosts: tuple[str, ...] = ()
    is_backend: bool = True
    is_frontend: bool = True
    auth_type: str = 'none'
    secret: str = ''
    env_var: str = ''
    header: str = DEFAULT_HEADER
    token: TokenSource | None = None
    auth_details: dict = dataclasses.field(default_factory=dict)   # what else its AuthSpec says (Basic, OAuth 2.0…)
    connection: dict = dataclasses.field(default_factory=dict)     # client certificate and proxy (WB-16): names only
    variables: dict = dataclasses.field(default_factory=dict)
    session_mode: str = 'captured'
    live_port: int = DEFAULT_LIVE_PORT
    bridge_port: int = DEFAULT_BRIDGE_PORT
    bridge_profile: str = ''


def _checked(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except ValueError as exc:
        raise InvalidValue(str(exc)) from exc


def check_base_url(url: str, *, required: bool = True) -> str:
    return _checked(validate_base_url, url, required=required)


def token_source(source: TokenSource | None, auth_type: str) -> dict | None:
    """The configuration as the environment keeps it, or None when nothing was filled in (a valid state: the
    token is not obtained automatically)."""
    if source is None:
        return None
    if source.mode == 'command':
        if not source.command.strip():
            return None
        found = {'mode': 'command', 'command': source.command.strip()}
    else:
        if not source.url.strip():
            return None
        check_base_url(source.url)
        if not source.token_path.strip():
            of_it = 'de la clave' if auth_type == 'api_key' else 'del token'
            raise InvalidValue(f'Escribe la ruta JSONPath {of_it} (p. ej. {DEFAULT_TOKEN_PATH}).')
        found = {'mode': 'http', 'method': source.method, 'url': source.url.strip(),
                 'headers': {k: v for k, v in source.headers.items() if k.strip()},
                 'token_path': source.token_path.strip()}
        if source.body is not None:
            found['body'] = source.body
        if source.expires_path.strip():
            found['expires_path'] = source.expires_path.strip()
    if source.timeout is not None:
        found['timeout'] = source.timeout
    return {**found, 'target_secret': source.target_secret.strip(), 'enabled': source.enabled}


DETAILS = ('in', 'username', 'grant', 'token_url', 'client_id', 'client_secret', 'scope', 'client_auth')


def _authentication(wanted: EnvironmentConfiguration, stored: dict) -> dict:
    """The same AuthSpec a request has (shared_kernel.auth); a bearer token or an API key may also be obtained."""
    auth = clean_auth({**{k: v for k, v in wanted.auth_details.items() if k in DETAILS}, 'type': wanted.auth_type,
                       'secret': wanted.secret, 'env_var': wanted.env_var, 'header': wanted.header}, inheritable=False)
    refresh = token_source(wanted.token, wanted.auth_type) if wanted.auth_type in ('bearer', 'api_key') else None
    if refresh:
        auth['refresh'] = refresh
        if stored.get('refresh') == refresh:   # obtained the same way: what is known of the current token still holds
            auth.update({k: stored[k] for k in ('token_refreshed_at', 'token_expires_at') if stored.get(k)})
    return auth


def configuration(wanted: EnvironmentConfiguration, others: list[Environment],
                  current: Environment | None = None) -> dict:
    """The fields of the environment; `others`: the rest of the project's."""
    check_base_url(wanted.base_url)
    check_base_url(wanted.ui_base_url, required=False)
    name = wanted.name.strip()
    if not name:
        raise InvalidValue('El nombre es obligatorio')
    if any(e.name.strip().lower() == name.lower() for e in others):
        raise InvalidValue(f'Ya existe un ambiente llamado «{name}» en este proyecto')
    if not wanted.is_backend and not wanted.is_frontend:
        raise InvalidValue('El ambiente debe servir backend, frontend, o ambos')
    auth = _authentication(wanted, current.auth if current else {})
    hosts = [_checked(validate_hostname, h) for h in wanted.trusted_hosts if h.strip()]
    kept = {k: v for k, v in (current.attributes if current else {}).items()}
    return {'name': name, 'base_url': wanted.base_url.strip(), 'ui_base_url': wanted.ui_base_url.strip(),
            'variables': {k: v for k, v in wanted.variables.items() if k.strip()}, 'auth': auth,
            'attributes': {**kept, 'trusted_hosts': hosts, 'is_backend': wanted.is_backend,
                           'is_frontend': wanted.is_frontend, 'ui_session_mode': wanted.session_mode,
                           'ui_live_port': wanted.live_port, 'ui_mcp_port': wanted.bridge_port,
                           'ui_mcp_profile': wanted.bridge_profile.strip(),
                           'connection': clean_connection(wanted.connection)}}


def configured(found: Environment) -> EnvironmentConfiguration:
    """What is configured of an environment, to be edited; what it never said takes its default."""
    auth, attributes = found.auth or {}, found.attributes
    refresh = auth.get('refresh') or {}
    known = {f.name for f in dataclasses.fields(TokenSource)}
    return EnvironmentConfiguration(
        name=found.name, base_url=found.base_url, ui_base_url=found.ui_base_url,
        trusted_hosts=tuple(attributes.get('trusted_hosts') or ()),
        is_backend=bool(attributes.get('is_backend', True)), is_frontend=bool(attributes.get('is_frontend', True)),
        auth_type=auth.get('type') or 'none', secret=auth.get('secret') or '', env_var=auth.get('env_var') or '',
        header=auth.get('header') or DEFAULT_HEADER,
        auth_details={k: auth[k] for k in DETAILS if auth.get(k)},
        token=TokenSource(**{k: v for k, v in refresh.items() if k in known and v is not None}) if refresh else None,
        variables=dict(found.variables), session_mode=attributes.get('ui_session_mode') or 'captured',
        live_port=int(attributes.get('ui_live_port') or DEFAULT_LIVE_PORT),
        bridge_port=int(attributes.get('ui_mcp_port') or DEFAULT_BRIDGE_PORT),
        bridge_profile=attributes.get('ui_mcp_profile') or '', connection=dict(attributes.get('connection') or {}))
