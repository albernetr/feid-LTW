"""Bruno collections: the collection's folder as a .zip (bruno.json, collection.bru, environments/*.bru and one .bru
file per request, in folders). The .bru language is blocks `name { … }`: some of `key: value` lines (a leading
`~` switches the line off), some of plain text (a body, a script, docs)."""
from __future__ import annotations

import json
import posixpath
import textwrap

from .model import (MAX_ITEMS, ImportedCollection, ImportedEnvironment, ImportedRequest, Row, is_secret_name,
                    normalize_variables)

_METHODS = ('get', 'post', 'put', 'patch', 'delete', 'head', 'options')
_TEXT_BLOCKS = ('body:json', 'body:text', 'body:xml', 'body:graphql', 'body:graphql:vars', 'body:sparql', 'docs',
                'tests', 'script:pre-request', 'script:post-response')


def blocks(text: str) -> dict[str, str]:
    """{block name: its content, dedented}. A block opens with `name {` (or `name [`) and closes with a `}` (or `]`)
    at the start of a line."""
    found, name, lines = {}, None, []
    for line in text.replace('\r\n', '\n').split('\n'):
        if name is None:
            stripped = line.strip()
            if stripped.endswith(('{', '[')) and not line.startswith(' '):
                name, lines = stripped[:-1].strip(), []
            continue
        if line.rstrip() in ('}', ']') and not line.startswith(' '):
            found[name] = textwrap.dedent('\n'.join(lines)).strip('\n')
            name = None
            continue
        lines.append(line)
    return found


def pairs(content: str) -> list[Row]:
    """`key: value` lines; `~key: value` is off."""
    rows = []
    for line in (content or '').split('\n'):
        line = line.strip()
        if not line or ':' not in line:
            continue
        on = not line.startswith('~')
        key, _, value = line.lstrip('~').partition(':')
        rows.append(Row(key.strip(), value.strip(), on))
    return rows


def _map(content: str) -> dict:
    return {r.key: r.value for r in pairs(content) if r.on}


def _auth(found: dict, mode: str, collection: ImportedCollection, where: str) -> dict:
    if mode in ('', 'inherit'):
        return {'type': 'inherit'}
    if mode == 'none':
        return {'type': 'none'}
    values = _map(found.get(f'auth:{mode}', ''))
    if mode == 'bearer':
        return {'type': 'bearer', 'secret': collection.credential(values.get('token', ''), where, 'token')}
    if mode == 'basic':
        return {'type': 'basic', 'username': values.get('username', ''),
                'secret': collection.credential(values.get('password', ''), where, 'password')}
    if mode == 'apikey':
        return {'type': 'api_key', 'header': values.get('key') or 'X-API-Key',
                'in': 'query' if values.get('placement') == 'queryparams' else 'header',
                'secret': collection.credential(values.get('value', ''), where, 'api key')}
    if mode == 'oauth2':
        grant = values.get('grant_type') or 'authorization_code'
        if grant not in ('client_credentials', 'password'):
            collection.warn(f'OAuth 2.0 con grant «{grant}» ({where}) todavía no se soporta: queda sin autenticación')
            return {'type': 'none'}
        auth = {'type': 'oauth2', 'grant': grant, 'token_url': values.get('access_token_url', ''),
                'client_id': values.get('client_id', ''), 'scope': values.get('scope', ''),
                'client_auth': 'header' if values.get('credentials_placement') == 'basic_auth_header' else 'body'}
        if values.get('client_secret'):
            auth['client_secret'] = collection.credential(values['client_secret'], where, 'client secret')
        if grant == 'password':
            auth.update(username=values.get('username', ''),
                        secret=collection.credential(values.get('password', ''), where, 'password'))
        return auth
    collection.warn(f'La autenticación «{mode}» ({where}) no se soporta: queda sin autenticación')
    return {'type': 'none'}


def _request(text: str, folder: str, collection: ImportedCollection) -> ImportedRequest | None:
    found = blocks(text)
    method = next((m for m in _METHODS if m in found), None)
    if method is None:
        return None
    meta, head = _map(found.get('meta', '')), _map(found[method])
    title = meta.get('name') or 'Sin nombre'
    norm = lambda value: normalize_variables(value, collection)      # noqa: E731
    address = norm(head.get('url', '').partition('?')[0])
    request = ImportedRequest(title=title, method=method.upper(), url=address, folder=folder,
                              headers=[Row(r.key, norm(r.value), r.on) for r in pairs(found.get('headers', ''))],
                              query=[Row(r.key, norm(r.value), r.on)
                                     for r in pairs(found.get('params:query') or found.get('query', ''))],
                              path_params={r.key: norm(r.value) for r in pairs(found.get('params:path', ''))},
                              description=found.get('docs', ''))
    kind = head.get('body', 'none')
    if kind == 'json':
        request.body_mode, request.body = 'json', norm(found.get('body:json', ''))
    elif kind in ('text', 'xml'):
        request.body_mode, request.body = kind, norm(found.get(f'body:{kind}', ''))
    elif kind == 'formUrlEncoded':
        request.body_mode = 'form'
        request.body = [Row(r.key, norm(r.value), r.on) for r in pairs(found.get('body:form-urlencoded', ''))]
    elif kind == 'multipartForm':
        request.body_mode, request.body = 'multipart', []
        for row in pairs(found.get('body:multipart-form', '')):
            if row.value.startswith('@file('):
                collection.warn(f'«{title}»: el archivo de la parte «{row.key}» no viene en la colección; adjúntalo en '
                                'el banco')
                row.value = ''
            request.body.append(Row(row.key, norm(row.value), row.on))
    elif kind == 'graphql':
        request.body_mode = 'graphql'
        request.body = {'query': found.get('body:graphql', ''), 'variables': found.get('body:graphql:vars', '')}
    else:
        if kind not in ('none', ''):
            collection.warn(f'«{title}»: el cuerpo de tipo «{kind}» no se soporta: queda vacío')
        request.body_mode = 'none'
    request.auth = _auth(found, head.get('auth', 'inherit'), collection, title)
    if any(found.get(b, '').strip() for b in ('script:pre-request', 'script:post-response', 'tests')):
        collection.warn('Los scripts y tests de Bruno no se importan; las aserciones se escriben en «Pruebas»')
    return request


def _environment(name: str, text: str) -> ImportedEnvironment:
    found = blocks(text)
    environment = ImportedEnvironment(name=name)
    environment.variables = _map(found.get('vars', ''))
    for line in found.get('vars:secret', '').replace(',', '\n').split('\n'):
        if line.strip():
            environment.secret.add(line.strip().lstrip('~'))
            environment.variables.setdefault(line.strip().lstrip('~'), '')
    environment.secret |= {k for k in environment.variables if is_secret_name(k)}
    return environment


def parse(files: dict[str, str]) -> ImportedCollection:
    """`files`: path inside the zip -> its text (only .bru and bruno.json)."""
    roots = [p for p in files if posixpath.basename(p) == 'bruno.json']
    root = posixpath.dirname(min(roots, key=len)) if roots else ''
    try:
        title = json.loads(files[roots[0]]).get('name') if roots else None
    except ValueError:
        title = None
    collection = ImportedCollection(format='Bruno', title=str(title or posixpath.basename(root) or 'Colección importada'))
    inherited = {'type': 'inherit'}
    settings = files.get(posixpath.join(root, 'collection.bru'))
    if settings:
        found = blocks(settings)
        inherited = _auth(found, _map(found.get('auth', '')).get('mode', 'none'), collection, 'colección')
        collection.description = found.get('docs', '')
        for row in pairs(found.get('vars:pre-request', '')):
            if row.on:
                collection.variables[row.key] = normalize_variables(row.value, collection)
    for path in sorted(files):
        relative = posixpath.relpath(path, root) if root else path
        if posixpath.basename(path) == 'folder.bru' and posixpath.dirname(relative):
            docs = blocks(files[path]).get('docs', '')
            if docs.strip():
                collection.folder_docs[' / '.join(posixpath.dirname(relative).split('/'))] = docs
            continue
        if not path.endswith('.bru') or relative in ('collection.bru',):
            continue
        if relative.startswith('environments/'):
            collection.environments.append(_environment(posixpath.basename(path)[:-4], files[path]))
            continue
        if len(collection.requests) >= MAX_ITEMS:
            collection.warn(f'Se importan las primeras {MAX_ITEMS} peticiones')
            break
        request = _request(files[path], ' / '.join(posixpath.dirname(relative).split('/')) if '/' in relative else '',
                           collection)
        if request is not None:
            if request.auth.get('type') == 'inherit' and inherited.get('type') != 'inherit':
                request.auth = dict(inherited)
            collection.requests.append(request)
    if not collection.requests and not collection.environments:
        collection.warn('No se encontraron peticiones .bru en el zip')
    return collection
