"""A collection as Postman v2.1 (WB-11), and its environments as Postman environments. Credentials go as
{{variables}} without value: the values never leave."""
from __future__ import annotations

import uuid

from . import scripts
from .model import ImportedCollection, ImportedEnvironment, ImportedRequest, Row

SCHEMA = 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json'


def _rows(rows: list[Row]) -> list[dict]:
    return [{'key': r.key, 'value': r.value, **({'disabled': True} if not r.on else {}),
             **({'description': r.description} if r.description else {})} for r in rows]


def _var(name: str) -> str:
    return '{{' + name + '}}' if name else ''


def auth(spec: dict) -> dict | None:
    kind = (spec or {}).get('type') or 'inherit'
    if kind == 'inherit':
        return None
    if kind == 'none':
        return {'type': 'noauth'}
    secret = _var(spec.get('secret') or spec.get('env_var') or '')
    pairs = lambda **values: [{'key': k, 'value': v, 'type': 'string'} for k, v in values.items()]   # noqa: E731
    if kind == 'bearer':
        return {'type': 'bearer', 'bearer': pairs(token=secret)}
    if kind == 'basic':
        return {'type': 'basic', 'basic': pairs(username=spec.get('username', ''), password=secret)}
    if kind == 'api_key':
        return {'type': 'apikey', 'apikey': pairs(key=spec.get('header') or 'X-API-Key', value=secret,
                                                  **{'in': 'query' if spec.get('in') == 'query' else 'header'})}
    if kind == 'oauth2':
        values = {'grant_type': 'password_credentials' if spec.get('grant') == 'password' else 'client_credentials',
                  'accessTokenUrl': spec.get('token_url', ''), 'clientId': spec.get('client_id', ''),
                  'clientSecret': _var(spec.get('client_secret', '')), 'scope': spec.get('scope', ''),
                  'client_authentication': 'header' if spec.get('client_auth') == 'header' else 'body'}
        if spec.get('grant') == 'password':
            values.update(username=spec.get('username', ''), password=secret)
        return {'type': 'oauth2', 'oauth2': pairs(**values)}
    return None


def _body(request: ImportedRequest) -> dict | None:
    mode = request.body_mode
    if mode in ('json', 'text', 'xml'):
        return {'mode': 'raw', 'raw': request.body or '', 'options': {'raw': {'language': mode}}}
    if mode == 'form':
        return {'mode': 'urlencoded', 'urlencoded': _rows(request.body or [])}
    if mode == 'multipart':
        parts = []
        for row in request.body or []:
            if row.key in request.files:
                parts.append({'key': row.key, 'type': 'file', 'src': request.files[row.key],
                              **({'disabled': True} if not row.on else {})})
            else:
                parts.append({'key': row.key, 'value': row.value, 'type': 'text', **({'disabled': True} if not row.on else {})})
        return {'mode': 'formdata', 'formdata': parts}
    if mode == 'graphql':
        body = request.body or {}
        return {'mode': 'graphql', 'graphql': {'query': body.get('query') or '', 'variables': body.get('variables') or ''}}
    return None


def _url(request: ImportedRequest) -> dict:
    enabled = [r for r in request.query if r.on]
    raw = request.url + ('?' + '&'.join(f'{r.key}={r.value}' for r in enabled) if enabled else '')
    url = {'raw': raw, 'query': _rows(request.query)}
    if request.path_params:
        url['variable'] = [{'key': k, 'value': v} for k, v in request.path_params.items()]
    return url


def _item(request: ImportedRequest, collection: ImportedCollection) -> dict:
    found = {'method': request.method, 'header': _rows(request.headers), 'url': _url(request)}
    body = _body(request)
    if body:
        found['body'] = body
    spec = auth(request.auth)
    if spec:
        found['auth'] = spec
    if request.description:
        found['description'] = request.description
    item = {'name': request.title, 'request': found}
    written, left = scripts.tests(request.assertions, scripts.POSTMAN)
    if left:
        collection.warn(f'«{request.title}»: reglas sin equivalente en Postman ({", ".join(sorted(set(left)))}) no se '
                        'exportan')
    if written:
        item['event'] = [{'listen': 'test', 'script': {'type': 'text/javascript', 'exec': '\n\n'.join(written).split('\n')}}]
    return item


def write(collection: ImportedCollection) -> dict:
    root: list = []
    folders: dict[str, list] = {'': root}
    for request in collection.requests:
        path = ''
        for name in [n.strip() for n in request.folder.split('/') if n.strip()]:
            parent, path = folders[path], f'{path}/{name}' if path else name
            if path not in folders:
                folder = {'name': name, 'item': []}
                if collection.folder_docs.get(path):
                    folder['description'] = collection.folder_docs[path]
                parent.append(folder)
                folders[path] = folder['item']
        folders[path].append(_item(request, collection))
    return {'info': {'_postman_id': str(uuid.uuid4()), 'name': collection.title, 'schema': SCHEMA,
                     'description': collection.description or 'Exportada de Local Test Workspace.'},
            'item': root,
            'variable': [{'key': k, 'value': v, **({'type': 'secret'} if k in collection.secret else {})}
                         for k, v in collection.variables.items()]}


def environment(found: ImportedEnvironment) -> dict:
    return {'id': str(uuid.uuid4()), 'name': found.name, '_postman_variable_scope': 'environment',
            'values': [{'key': k, 'value': v, 'type': 'secret' if k in found.secret else 'default', 'enabled': True}
                       for k, v in found.variables.items()]}
