"""A collection as a Bruno folder (WB-11): bruno.json, collection.bru, environments/*.bru and one .bru per request,
in its folders. What this writes is what `bruno.parse` reads back."""
from __future__ import annotations

import json
import re

from . import scripts
from .model import ImportedCollection, ImportedEnvironment, ImportedRequest, Row

_BODY = {'json': 'json', 'text': 'text', 'xml': 'xml', 'form': 'formUrlEncoded', 'multipart': 'multipartForm',
         'graphql': 'graphql', 'none': 'none'}
_AUTH = {'inherit': 'inherit', 'none': 'none', 'bearer': 'bearer', 'basic': 'basic', 'api_key': 'apikey',
         'oauth2': 'oauth2'}


def _one_line(value) -> str:
    return str(value if value is not None else '').replace('\r', ' ').replace('\n', ' ')


def _pairs(name: str, rows) -> str:
    """A `key: value` block; a row switched off starts with `~`."""
    lines = []
    for row in rows:
        key, value, on = (row.key, row.value, row.on) if isinstance(row, Row) else (*row, True)
        if key:
            lines.append(f'  {"" if on else "~"}{_one_line(key)}: {_one_line(value)}')
    return f'{name} {{\n' + '\n'.join(lines) + '\n}\n' if lines else ''


def _text(name: str, content: str) -> str:
    if not (content or '').strip():
        return ''
    body = '\n'.join(f'  {line}' if line else '' for line in content.replace('\r\n', '\n').split('\n'))
    return f'{name} {{\n{body}\n}}\n'


def _var(name: str) -> str:
    return '{{' + name + '}}' if name else ''


def _auth(spec: dict) -> str:
    kind = spec.get('type') or 'inherit'
    secret = _var(spec.get('secret') or spec.get('env_var') or '')
    if kind == 'bearer':
        return _pairs('auth:bearer', [('token', secret)])
    if kind == 'basic':
        return _pairs('auth:basic', [('username', spec.get('username', '')), ('password', secret)])
    if kind == 'api_key':
        return _pairs('auth:apikey', [('key', spec.get('header') or 'X-API-Key'), ('value', secret),
                                      ('placement', 'queryparams' if spec.get('in') == 'query' else 'header')])
    if kind == 'oauth2':
        rows = [('grant_type', spec.get('grant') or 'client_credentials'), ('access_token_url', spec.get('token_url', '')),
                ('client_id', spec.get('client_id', '')), ('client_secret', _var(spec.get('client_secret', ''))),
                ('scope', spec.get('scope', '')),
                ('credentials_placement', 'basic_auth_header' if spec.get('client_auth') == 'header' else 'body')]
        if spec.get('grant') == 'password':
            rows += [('username', spec.get('username', '')), ('password', secret)]
        return _pairs('auth:oauth2', rows)
    return ''


def request_file(request: ImportedRequest, position: int, collection: ImportedCollection) -> str:
    mode = _BODY.get(request.body_mode, 'none')
    kind = _AUTH.get((request.auth or {}).get('type') or 'inherit', 'inherit')
    parts = [_pairs('meta', [('name', request.title), ('type', 'http'), ('seq', str(position))]),
             _pairs(request.method.lower(), [('url', request.url), ('body', mode), ('auth', kind)]),
             _pairs('params:query', request.query),
             _pairs('params:path', list(request.path_params.items())),
             _pairs('headers', request.headers), _auth(request.auth or {})]
    if mode in ('json', 'text', 'xml'):
        parts.append(_text(f'body:{mode}', request.body or ''))
    elif mode == 'formUrlEncoded':
        parts.append(_pairs('body:form-urlencoded', request.body or []))
    elif mode == 'multipartForm':
        parts.append(_pairs('body:multipart-form', [
            Row(r.key, f'@file({request.files[r.key]})' if r.key in request.files else r.value, r.on)
            for r in request.body or []]))
    elif mode == 'graphql':
        parts.append(_text('body:graphql', (request.body or {}).get('query') or ''))
        parts.append(_text('body:graphql:vars', (request.body or {}).get('variables') or ''))
    parts.append(_pairs('vars:pre-request', list(request.variables.items())))
    written, left = scripts.tests(request.assertions, scripts.BRUNO)
    if left:
        collection.warn(f'«{request.title}»: reglas sin equivalente en Bruno ({", ".join(sorted(set(left)))}) no se '
                        'exportan')
    parts.append(_text('tests', '\n\n'.join(written)))
    parts.append(_text('docs', request.description))
    return '\n'.join(p for p in parts if p)


def _name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', '-', (text or '').strip()).strip(' .')[:120] or 'Sin nombre'


def environment_file(found: ImportedEnvironment) -> str:
    text = _pairs('vars', [(k, '' if k in found.secret else v) for k, v in found.variables.items()
                           if k not in found.secret])
    if found.secret:
        text += 'vars:secret [\n' + ',\n'.join(f'  {k}' for k in sorted(found.secret)) + '\n]\n'
    return text or 'vars {\n}\n'


def write(collection: ImportedCollection) -> dict[str, str]:
    """path inside the zip -> text."""
    root = _name(collection.title)
    files = {f'{root}/bruno.json': json.dumps({'version': '1', 'name': collection.title, 'type': 'collection',
                                               'ignore': ['node_modules', '.git']}, indent=2, ensure_ascii=False)}
    settings = _pairs('vars:pre-request', [(k, v) for k, v in collection.variables.items() if k not in collection.secret])
    files[f'{root}/collection.bru'] = (settings or 'auth {\n  mode: none\n}\n') + _text('docs', collection.description)
    for path, docs in collection.folder_docs.items():     # a folder's documentation (WB-18)
        folder = '/'.join(_name(n) for n in path.split('/') if n.strip())
        files[f'{root}/{folder}/folder.bru'] = _pairs('meta', [('name', path.split(' / ')[-1])]) + '\n' + \
            _text('docs', docs)
    for environment in collection.environments:
        files[f'{root}/environments/{_name(environment.name)}.bru'] = environment_file(environment)
    taken: set[str] = set()
    for position, request in enumerate(collection.requests, start=1):
        folder = '/'.join(_name(n) for n in request.folder.split('/') if n.strip())
        base = f'{root}/{folder + "/" if folder else ""}{_name(request.title)}'
        path, n = f'{base}.bru', 2
        while path.casefold() in taken:
            path, n = f'{base} ({n}).bru', n + 1
        taken.add(path.casefold())
        files[path] = request_file(request, position, collection)
    return files
