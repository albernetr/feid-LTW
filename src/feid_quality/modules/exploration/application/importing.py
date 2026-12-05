"""From an imported collection to what is written (WB-10, Q-024): its destinations — each base URL its requests go
to, proposed as an environment of the project (the one with that base URL if there is one) — and, once the person
decides, the items of the collection, the collection's variables and the environments to create. Pure: it receives
the project's environments and answers what to write; the capability writes it."""
from __future__ import annotations

import dataclasses
import re
from collections import Counter
from urllib.parse import urlsplit

from ..domain.importers import ImportedCollection, ImportedRequest, Row, secret_name

_ORIGIN_VARIABLE = re.compile(r'^\{\{\s*([^{}]+?)\s*\}\}')
REUSE, CREATE, NONE = 'reuse', 'create', 'none'


@dataclasses.dataclass
class Destination:
    key: str                     # its base URL; for a variable without a value, '{{name}}'
    base_url: str
    name: str                    # how the environment would be called
    source: str                  # where it comes from, in words
    requests: int = 0            # how many requests go there
    environment_id: str | None = None      # the project's environment with that base URL, if any
    environment_name: str | None = None
    action: str = NONE
    variables: dict = dataclasses.field(default_factory=dict)     # of the file's environment, for a new one

    def as_dict(self) -> dict:
        return dataclasses.asdict(self)


def _origin(url: str) -> tuple[str, str, str]:
    """(kind 'variable'|'url'|'', the variable or the base URL, the rest of the address)."""
    url = (url or '').strip()
    match = _ORIGIN_VARIABLE.match(url)
    if match:
        return 'variable', match.group(1), url[match.end():]
    if url.startswith(('http://', 'https://')):
        parts = urlsplit(url)
        return 'url', f'{parts.scheme}://{parts.netloc}', url[len(f'{parts.scheme}://{parts.netloc}'):]
    return '', '', url


def _base(value: str) -> str:
    """A variable's value as a base URL, or '' (it may carry a path: https://host/api)."""
    value = (value or '').strip().rstrip('/')
    return value if value.startswith(('http://', 'https://')) else ''


def _primary(variable: str, imported: ImportedCollection) -> tuple[str, str]:
    """(base URL, from where) of a variable: the first environment of the file that gives it one, or the collection."""
    for environment in imported.environments:
        if _base(environment.variables.get(variable, '')):
            return _base(environment.variables[variable]), environment.name
    return _base(imported.variables.get(variable, '')), ''


def origin_variables(imported: ImportedCollection) -> set[str]:
    return {name for kind, name, _ in (_origin(r.url) for r in imported.requests) if kind == 'variable'}


def destinations(imported: ImportedCollection, known: list[dict], in_project: bool = True) -> list[Destination]:
    """Where its requests go, each one with the project's environment that has its base URL (reused) or proposed
    as a new one. `known`: the project's environments [{id, name, base_url}]; outside a project there are none,
    and no environment is proposed."""
    by_base = {(e.get('base_url') or '').rstrip('/'): e for e in known}
    found: dict[str, Destination] = {}

    def add(base: str, name: str, source: str, variables: dict | None = None) -> Destination:
        key = base
        if key not in found:
            match = by_base.get(base)
            found[key] = Destination(key=key, base_url=base, name=name, source=source,
                                     environment_id=match['id'] if match else None,
                                     environment_name=match['name'] if match else None,
                                     variables=dict(variables or {}))
        return found[key]
    origins = origin_variables(imported)
    for environment in imported.environments:     # every environment of the file is a place it runs
        for variable in sorted(origins):
            base = _base(environment.variables.get(variable, ''))
            if base:
                add(base, environment.name, f'ambiente «{environment.name}» del archivo',
                    {k: v for k, v in environment.variables.items() if k not in origins})
    for request in imported.requests:
        kind, origin, _ = _origin(request.url)
        if kind == 'url':
            add(origin, urlsplit(origin).netloc, 'las direcciones de las peticiones').requests += 1
        elif kind == 'variable':
            base, where = _primary(origin, imported)
            if base:
                add(base, where or urlsplit(base).netloc,
                    f'ambiente «{where}» del archivo' if where else f'variable {{{{{origin}}}}}').requests += 1
            else:
                add('{{' + origin + '}}', origin, f'variable {{{{{origin}}}}} sin valor en el archivo').requests += 1
    ordered = sorted(found.values(), key=lambda d: -d.requests)
    busiest = ordered[0].key if ordered else None
    for destination in ordered:
        if destination.environment_id:
            destination.action = REUSE
        elif not in_project:
            destination.action = NONE       # outside a project there are no environments
        elif imported.format != 'HAR' or destination.key == busiest:
            destination.action = CREATE if destination.base_url.startswith('http') else NONE
    return ordered


def _secret_text(text, secret: set[str]):
    """{{variable}} of a credential -> {{secret:NAME}}: its value was never imported."""
    if not isinstance(text, str) or '{{' not in text:
        return text
    return re.sub(r'\{\{\s*([^{}:]+?)\s*\}\}',
                  lambda m: '{{secret:' + secret_name(m.group(1)) + '}}' if m.group(1).strip() in secret else m.group(0),
                  text)


def _rows(rows: list[Row], secret: set[str]) -> list[dict]:
    return [{**r.as_draft(), 'value': _secret_text(r.value, secret)} for r in rows]


def _draft(request: ImportedRequest, environment_id: str, address: str, secret: set[str]) -> dict:
    """The request as a tab of the bench keeps it (what a collection item runs)."""
    scheme = 'http' if address.startswith('http://') else 'https'
    draft = {'kind': 'api', 'name': request.title, 'method': request.method, 'scheme': scheme,
             'env_id': environment_id, 'url': _secret_text(address, secret),
             'headers': _rows(request.headers, secret), 'query': _rows(request.query, secret), 'variables': [],
             'path_params': {k: _secret_text(v, secret) for k, v in request.path_params.items()},
             'body_mode': request.body_mode, 'body': '', 'body_fields': [], 'graphql': {'query': '', 'variables': ''},
             'auth': dict(request.auth), 'timeout': 20, 'follow_redirects': False, 'verify_tls': True}
    if request.body_mode in ('json', 'text', 'xml'):
        draft['body'] = _secret_text(request.body or '', secret)
    elif request.body_mode in ('form', 'multipart'):
        draft['body_fields'] = _rows(request.body or [], secret)
    elif request.body_mode == 'graphql':
        body = request.body or {}
        draft['graphql'] = {'query': body.get('query') or '', 'variables': _secret_text(body.get('variables') or '',
                                                                                         secret)}
    return draft


@dataclasses.dataclass
class Plan:
    items: list[dict]                   # {title, folder, request, note}
    variables: dict                     # of the collection
    environments: dict                  # destination key -> {name, base_url, variables} to create
    merge: dict                         # environment id -> variables it lacks
    secrets: dict                       # name -> where its value is


def plan(imported: ImportedCollection, chosen: list[Destination], environment_ids: dict[str, str]) -> Plan:
    """What to write. `chosen`: the destinations as the person left them; `environment_ids`: destination key ->
    the id of the environment it goes to (reused or just created)."""
    secret = set(imported.secret) | {v for e in imported.environments for v in e.secret}
    origins = origin_variables(imported)
    by_key = {d.key: d for d in chosen}
    items = []
    for request in imported.requests:
        kind, origin, rest = _origin(request.url)
        key = origin if kind == 'url' else (_primary(origin, imported)[0] or '{{' + origin + '}}') if kind else ''
        destination = by_key.get(key)
        environment_id = environment_ids.get(key) if destination and destination.action != NONE else None
        if environment_id:
            address = rest or '/'
        elif destination and destination.base_url.startswith('http'):
            address = destination.base_url + rest           # a full address: it runs without an environment
        else:
            address = request.url
        items.append({'title': request.title, 'folder': request.folder,
                      'request': _draft(request, environment_id or '', address, secret),
                      'note': request.description})
    variables = {k: _secret_text(v, secret) for k, v in imported.variables.items()
                 if k not in secret and k not in origins}
    environments = {d.key: {'name': d.name, 'base_url': d.base_url,
                            'variables': {k: v for k, v in d.variables.items() if k not in secret}}
                    for d in chosen if d.action == CREATE and d.base_url.startswith('http')}
    merge = {}
    for d in chosen:
        if d.action == REUSE and d.environment_id and d.variables:
            merge[d.environment_id] = {k: v for k, v in d.variables.items() if k not in secret}
    return Plan(items=items, variables=variables, environments=environments, merge=merge,
                secrets=dict(imported.secrets_needed) | {secret_name(v): f'el valor de {{{{{v}}}}} en el archivo original'
                                                         for v in secret})


def summary(imported: ImportedCollection) -> dict:
    folders = {r.folder for r in imported.requests if r.folder}
    return {'format': imported.format, 'title': imported.title, 'requests': len(imported.requests),
            'folders': len(folders), 'environments': [e.name for e in imported.environments],
            'methods': dict(Counter(r.method for r in imported.requests)), 'warnings': list(imported.warnings)}
