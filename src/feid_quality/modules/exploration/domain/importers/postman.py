"""Postman collections v2.0/v2.1 (and a Postman environment beside them)."""
from __future__ import annotations

from .model import (MAX_ITEMS, ImportedCollection, ImportedEnvironment, ImportedRequest, Row, is_secret_name,
                    normalize_variables)


def looks_like(data) -> bool:
    return isinstance(data, dict) and isinstance(data.get('info'), dict) and isinstance(data.get('item'), list)


def looks_like_environment(data) -> bool:
    return isinstance(data, dict) and isinstance(data.get('values'), list) and 'name' in data and 'item' not in data


def environment(data: dict) -> ImportedEnvironment:
    found = ImportedEnvironment(name=str(data.get('name') or 'Ambiente'))
    for value in data.get('values') or []:
        if not isinstance(value, dict) or not value.get('key') or value.get('enabled') is False:
            continue
        found.variables[value['key']] = str(value.get('value') if value.get('value') is not None else '')
        if value.get('type') == 'secret' or is_secret_name(value['key']):
            found.secret.add(value['key'])
    return found


def _pairs(values) -> dict:
    """Postman's [{key, value}] of an auth block."""
    return {v.get('key'): v.get('value') for v in values or [] if isinstance(v, dict)}


def _auth(auth, collection: ImportedCollection, where: str) -> dict | None:
    """None: it says nothing (it inherits its folder's or the collection's)."""
    if not isinstance(auth, dict) or not auth.get('type'):
        return None
    kind = auth['type']
    if kind == 'noauth':
        return {'type': 'none'}
    if kind == 'inherit':
        return None
    values = _pairs(auth.get(kind))
    if kind == 'bearer':
        return {'type': 'bearer', 'secret': collection.credential(str(values.get('token') or ''), where, 'token')}
    if kind == 'basic':
        return {'type': 'basic', 'username': str(values.get('username') or ''),
                'secret': collection.credential(str(values.get('password') or ''), where, 'password')}
    if kind == 'apikey':
        return {'type': 'api_key', 'header': str(values.get('key') or 'X-API-Key'),
                'in': 'query' if values.get('in') == 'query' else 'header',
                'secret': collection.credential(str(values.get('value') or ''), where, 'api key')}
    if kind == 'oauth2':
        grant = values.get('grant_type') or 'authorization_code'
        if grant not in ('client_credentials', 'password', 'password_credentials'):
            collection.warn(f'OAuth 2.0 con grant «{grant}» ({where}) todavía no se soporta: queda sin autenticación')
            return {'type': 'none'}
        found = {'type': 'oauth2', 'grant': 'client_credentials' if grant == 'client_credentials' else 'password',
                 'token_url': str(values.get('accessTokenUrl') or ''), 'client_id': str(values.get('clientId') or ''),
                 'scope': str(values.get('scope') or ''),
                 'client_auth': 'header' if values.get('client_authentication') == 'header' else 'body'}
        if values.get('clientSecret'):
            found['client_secret'] = collection.credential(str(values['clientSecret']), where, 'client secret')
        if found['grant'] == 'password':
            found.update(username=str(values.get('username') or ''),
                         secret=collection.credential(str(values.get('password') or ''), where, 'password'))
        return found
    collection.warn(f'La autenticación «{kind}» ({where}) no se soporta: queda sin autenticación')
    return {'type': 'none'}


def _rows(values, collection: ImportedCollection) -> list[Row]:
    return [Row(str(v.get('key') or ''), normalize_variables(str(v.get('value') if v.get('value') is not None else ''),
                                                             collection), v.get('disabled') is not True,
                str(v.get('description') or '') if isinstance(v.get('description'), str) else '')
            for v in values or [] if isinstance(v, dict) and v.get('key')]


def _url(url, collection: ImportedCollection) -> tuple[str, list[Row], dict]:
    """(the address without its query, the query rows, the values of its :path parameters)."""
    if isinstance(url, str):
        raw, query, path_params = url, [], {}
    else:
        url = url or {}
        raw = url.get('raw') or ''
        query = _rows(url.get('query'), collection)
        path_params = {v['key']: normalize_variables(str(v.get('value') or ''), collection)
                       for v in url.get('variable') or [] if isinstance(v, dict) and v.get('key')}
    address, _, written = raw.partition('?')
    if written and not query:      # a plain string: its query, as written
        for pair in written.split('&'):
            key, _, value = pair.partition('=')
            if key:
                query.append(Row(key, normalize_variables(value, collection)))
    return normalize_variables(address, collection), query, path_params


def _body(request: ImportedRequest, body, collection: ImportedCollection) -> None:
    if not isinstance(body, dict) or not body.get('mode') or body.get('disabled'):
        request.body_mode = 'none'
        return
    mode = body['mode']
    if mode == 'raw':
        language = ((body.get('options') or {}).get('raw') or {}).get('language') or 'text'
        request.body_mode = {'json': 'json', 'xml': 'xml'}.get(language, 'text')
        request.body = normalize_variables(body.get('raw') or '', collection)
        if request.body_mode == 'json' and not request.body.strip():
            request.body_mode = 'none'
    elif mode == 'urlencoded':
        request.body_mode, request.body = 'form', _rows(body.get('urlencoded'), collection)
    elif mode == 'formdata':
        request.body_mode, request.body = 'multipart', []
        for part in body.get('formdata') or []:
            if not isinstance(part, dict) or not part.get('key'):
                continue
            if part.get('type') == 'file':
                collection.warn(f'«{request.title}»: el archivo de la parte «{part["key"]}» no viene en la colección; '
                                'adjúntalo en el banco')
                request.body.append(Row(part['key'], '', part.get('disabled') is not True))
            else:
                request.body.append(Row(part['key'], normalize_variables(str(part.get('value') or ''), collection),
                                        part.get('disabled') is not True))
    elif mode == 'graphql':
        graphql = body.get('graphql') or {}
        request.body_mode = 'graphql'
        request.body = {'query': graphql.get('query') or '', 'variables': graphql.get('variables') or ''}
    else:
        collection.warn(f'«{request.title}»: el cuerpo de tipo «{mode}» no se soporta: queda vacío')
        request.body_mode = 'none'


def _scripts(item: dict, collection: ImportedCollection, where: str) -> None:
    scripts = [e for e in item.get('event') or [] if isinstance(e, dict)
               and any(line.strip() for line in ((e.get('script') or {}).get('exec') or []))]
    if scripts:
        collection.warn(f'Los scripts de Postman (pre-request y tests) no se importan ({where}); las aserciones se '
                        'escriben en «Pruebas»')


def _walk(items, folder: str, inherited: dict | None, collection: ImportedCollection) -> None:
    for item in items or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or 'Sin nombre').strip()
        if isinstance(item.get('item'), list):          # a folder
            _scripts(item, collection, f'carpeta «{name}»')
            if isinstance(item.get('description'), str) and item['description'].strip():
                collection.folder_docs[f'{folder} / {name}' if folder else name] = item['description']
            own = _auth(item.get('auth'), collection, name)
            _walk(item['item'], f'{folder} / {name}' if folder else name, own or inherited, collection)
            continue
        if len(collection.requests) >= MAX_ITEMS:
            collection.warn(f'Se importan las primeras {MAX_ITEMS} peticiones')
            return
        raw = item.get('request')
        if isinstance(raw, str):
            raw = {'method': 'GET', 'url': raw}
        if not isinstance(raw, dict):
            continue
        _scripts(item, collection, f'«{name}»')
        address, query, path_params = _url(raw.get('url'), collection)
        request = ImportedRequest(title=name, method=str(raw.get('method') or 'GET').upper(), url=address,
                                  folder=folder, query=query, path_params=path_params,
                                  headers=_rows([h for h in raw.get('header') or [] if isinstance(h, dict)], collection),
                                  description=raw.get('description') if isinstance(raw.get('description'), str) else '')
        _body(request, raw.get('body'), collection)
        auth = _auth(raw.get('auth'), collection, name) or inherited
        request.auth = auth or {'type': 'inherit'}
        collection.requests.append(request)


def parse(data: dict, environments: list[dict] = ()) -> ImportedCollection:
    info = data['info']
    schema = str(info.get('schema') or '')
    collection = ImportedCollection(format='Postman', title=str(info.get('name') or 'Colección importada'),
                                    description=info['description'] if isinstance(info.get('description'), str) else '')
    if schema and 'v2' not in schema:
        collection.warn('La colección no es v2.x: puede faltar algo; expórtala de nuevo como Collection v2.1')
    for variable in data.get('variable') or []:
        if isinstance(variable, dict) and variable.get('key') and variable.get('disabled') is not True:
            collection.variables[variable['key']] = normalize_variables(
                str(variable.get('value') if variable.get('value') is not None else ''), collection)
            if variable.get('type') == 'secret' or is_secret_name(variable['key']):
                collection.secret.add(variable['key'])
    _scripts(data, collection, 'colección')
    _walk(data['item'], '', _auth(data.get('auth'), collection, 'colección'), collection)
    collection.environments = [environment(e) for e in environments]
    return collection


