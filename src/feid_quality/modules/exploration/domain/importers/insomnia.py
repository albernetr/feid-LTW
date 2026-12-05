"""Insomnia exports v4 (JSON): a workspace, its request groups, requests and environments (base and sub)."""
from __future__ import annotations

import json
import re

from .model import (MAX_ITEMS, ImportedCollection, ImportedEnvironment, ImportedRequest, Row, is_secret_name,
                    normalize_variables)

_THEIRS = re.compile(r'\{\{\s*_\.([^{}]+?)\s*\}\}')     # {{ _.baseUrl }} -> {{baseUrl}}


def looks_like(data) -> bool:
    return isinstance(data, dict) and data.get('_type') == 'export' and isinstance(data.get('resources'), list)


def _text(value, collection: ImportedCollection) -> str:
    text = str(value if value is not None else '')
    if '{%' in text:
        collection.warn('Las etiquetas de plantilla de Insomnia ({% … %}) no se traducen: quedan como están')
    return normalize_variables(_THEIRS.sub(lambda m: '{{' + m.group(1).strip() + '}}', text), collection)


def _rows(values, collection: ImportedCollection) -> list[Row]:
    return [Row(str(v.get('name') or ''), _text(v.get('value'), collection), not v.get('disabled'),
                str(v.get('description') or ''))
            for v in values or [] if isinstance(v, dict) and v.get('name')]


def _auth(auth, collection: ImportedCollection, where: str) -> dict:
    if not isinstance(auth, dict) or not auth.get('type') or auth.get('disabled'):
        return {'type': 'inherit'}
    kind = auth['type']
    if kind == 'none':
        return {'type': 'none'}
    if kind == 'bearer':
        return {'type': 'bearer', 'secret': collection.credential(_text(auth.get('token'), collection), where, 'token')}
    if kind == 'basic':
        return {'type': 'basic', 'username': _text(auth.get('username'), collection),
                'secret': collection.credential(_text(auth.get('password'), collection), where, 'password')}
    if kind == 'apikey':
        return {'type': 'api_key', 'header': _text(auth.get('key'), collection) or 'X-API-Key',
                'in': 'query' if auth.get('addTo') == 'queryParams' else 'header',
                'secret': collection.credential(_text(auth.get('value'), collection), where, 'api key')}
    if kind == 'oauth2':
        grant = auth.get('grantType') or 'authorization_code'
        if grant not in ('client_credentials', 'password'):
            collection.warn(f'OAuth 2.0 con grant «{grant}» ({where}) todavía no se soporta: queda sin autenticación')
            return {'type': 'none'}
        found = {'type': 'oauth2', 'grant': grant, 'token_url': _text(auth.get('accessTokenUrl'), collection),
                 'client_id': _text(auth.get('clientId'), collection), 'scope': _text(auth.get('scope'), collection),
                 'client_auth': 'body' if auth.get('credentialsInBody', True) else 'header'}
        if auth.get('clientSecret'):
            found['client_secret'] = collection.credential(_text(auth['clientSecret'], collection), where,
                                                           'client secret')
        if grant == 'password':
            found.update(username=_text(auth.get('username'), collection),
                         secret=collection.credential(_text(auth.get('password'), collection), where, 'password'))
        return found
    collection.warn(f'La autenticación «{kind}» ({where}) no se soporta: queda sin autenticación')
    return {'type': 'none'}


def _body(request: ImportedRequest, body, collection: ImportedCollection) -> None:
    body = body if isinstance(body, dict) else {}
    mime = (body.get('mimeType') or '').split(';')[0].strip()
    if not mime and not body.get('text'):
        request.body_mode = 'none'
    elif mime == 'application/x-www-form-urlencoded':
        request.body_mode, request.body = 'form', _rows(body.get('params'), collection)
    elif mime == 'multipart/form-data':
        request.body_mode, request.body = 'multipart', []
        for part in body.get('params') or []:
            if not isinstance(part, dict) or not part.get('name'):
                continue
            if part.get('type') == 'file':
                collection.warn(f'«{request.title}»: el archivo de la parte «{part["name"]}» no viene en la exportación; '
                                'adjúntalo en el banco')
            request.body.append(Row(part['name'], '' if part.get('type') == 'file' else _text(part.get('value'),
                                                                                                 collection),
                                    not part.get('disabled')))
    elif mime == 'application/graphql':
        try:
            graphql = json.loads(body.get('text') or '{}')
        except ValueError:
            graphql = {'query': body.get('text') or ''}
        variables = graphql.get('variables')
        request.body_mode = 'graphql'
        request.body = {'query': graphql.get('query') or '',
                        'variables': json.dumps(variables, indent=2) if isinstance(variables, dict) and variables else ''}
    else:
        request.body_mode = 'json' if 'json' in mime or not mime else 'xml' if 'xml' in mime else 'text'
        request.body = _text(body.get('text'), collection)


def parse(data: dict) -> ImportedCollection:
    resources = [r for r in data['resources'] if isinstance(r, dict) and r.get('_id')]
    by_id = {r['_id']: r for r in resources}
    workspace = next((r for r in resources if r.get('_type') == 'workspace'), {})
    collection = ImportedCollection(format='Insomnia', title=str(workspace.get('name') or 'Colección importada'))

    def folder_of(resource: dict) -> str:
        names, parent = [], by_id.get(resource.get('parentId'))
        while parent and parent.get('_type') == 'request_group':
            names.insert(0, str(parent.get('name') or ''))
            parent = by_id.get(parent.get('parentId'))
        return ' / '.join(n for n in names if n)

    environments = [r for r in resources if r.get('_type') == 'environment']
    base = next((e for e in environments if by_id.get(e.get('parentId'), {}).get('_type') != 'environment'), None)
    if base:
        for key, value in (base.get('data') or {}).items():
            if isinstance(value, (str, int, float, bool)):
                collection.variables[key] = _text(value, collection)
                if is_secret_name(key):
                    collection.secret.add(key)
    for environment in environments:
        if environment is base:
            continue
        found = ImportedEnvironment(name=str(environment.get('name') or 'Ambiente'))
        for key, value in (environment.get('data') or {}).items():
            if isinstance(value, (str, int, float, bool)):
                found.variables[key] = _text(value, collection)
                if is_secret_name(key):
                    found.secret.add(key)
        collection.environments.append(found)
    for resource in resources:
        if resource.get('_type') != 'request':
            continue
        if len(collection.requests) >= MAX_ITEMS:
            collection.warn(f'Se importan las primeras {MAX_ITEMS} peticiones')
            break
        name = str(resource.get('name') or 'Sin nombre')
        address, _, written = _text(resource.get('url'), collection).partition('?')
        request = ImportedRequest(title=name, method=str(resource.get('method') or 'GET').upper(), url=address,
                                  folder=folder_of(resource), headers=_rows(resource.get('headers'), collection),
                                  query=_rows(resource.get('parameters'), collection),
                                  description=str(resource.get('description') or ''))
        for pair in written.split('&') if written else ():
            key, _, value = pair.partition('=')
            if key:
                request.query.append(Row(key, value))
        _body(request, resource.get('body'), collection)
        request.auth = _auth(resource.get('authentication'), collection, name)
        collection.requests.append(request)
    if any(r.get('_type') in ('request_group',) and (r.get('authentication') or {}).get('type') for r in resources):
        collection.warn('La autenticación de las carpetas de Insomnia no se hereda: revisa las peticiones que la usaban')
    return collection
