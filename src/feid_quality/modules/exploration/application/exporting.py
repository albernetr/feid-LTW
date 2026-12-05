"""What the bench keeps, as a collection of another client (WB-11): the items of a collection (the tabs' drafts) or
the API tests of a project (their technical step), with the environments they run on. Each environment becomes
one of the other client's, with its base URL as a variable; a request inherits it as {{baseUrl}}. No secret value
leaves: {{secret:NAME}} and the authentication's secrets go as {{NAME}}, a variable without value."""
from __future__ import annotations

import io
import json
import re
import zipfile

from ..domain.importers import ImportedCollection, ImportedEnvironment, ImportedRequest, Row
from ..domain.importers import bruno_writer, postman_writer

_SECRET = re.compile(r'\{\{\s*secret:([^{}]+?)\s*\}\}')
_MARK = '{{@@base:{}}}'
FORMATS = ('postman', 'bruno')


class Exporting:
    """Collects requests and the environments they use, then writes them in one format."""

    def __init__(self, title: str, variables: dict | None = None, description: str = '',
                 folder_docs: dict | None = None) -> None:
        self.collection = ImportedCollection(format='LTW', title=title, description=description or '',
                                             folder_docs=dict(folder_docs or {}))
        self.collection.variables = dict(variables or {})
        self._environments: dict[str, dict] = {}       # id -> the environment record
        self._secrets: set[str] = set()

    # ------------------------------------------------------------------ texts

    def _text(self, value) -> str:
        """{{secret:NAME}} -> {{NAME}}, remembered as a variable without value."""
        text = '' if value is None else str(value)
        for name in _SECRET.findall(text):
            self._secrets.add(name.strip())
        return _SECRET.sub(lambda m: '{{' + m.group(1).strip() + '}}', text)

    def _auth(self, spec: dict, environment: dict | None) -> dict:
        spec = dict(spec or {'type': 'inherit'})
        if spec.get('type', 'inherit') == 'inherit':     # the other client has no environment authentication
            spec = dict((environment or {}).get('auth') or {'type': 'none'})
        for key in ('secret', 'env_var', 'client_secret'):
            if spec.get(key):
                self._secrets.add(spec[key])
        return {k: self._text(v) if isinstance(v, str) else v for k, v in spec.items()
                if k not in ('refresh', 'token_refreshed_at', 'token_expires_at')}

    def _base(self, environment: dict | None) -> str:
        if not environment:
            return ''
        self._environments.setdefault(environment['id'], environment)
        return _MARK.format(environment['id'])      # its name is known once every request is in

    # ------------------------------------------------------------------ requests

    def _rows(self, rows) -> list[Row]:
        return [Row(str(r.get('key') or ''), self._text(r.get('value')), r.get('on', True) is not False,
                    str(r.get('description') or '')) for r in rows or [] if str(r.get('key') or '').strip()]

    def _from_mapping(self, values: dict, disabled: dict | None = None, descriptions: dict | None = None) -> list[Row]:
        rows = [Row(k, self._text(v), True, (descriptions or {}).get(k, '')) for k, v in (values or {}).items()]
        rows += [Row(k, self._text(v), False, (descriptions or {}).get(k, '')) for k, v in (disabled or {}).items()]
        return rows

    def add_draft(self, title: str, folder: str, draft: dict, environment: dict | None, docs: str = '') -> None:
        """An item of a collection: the tab's draft (rows, the body as text)."""
        url = (draft.get('url') or '').strip()
        address = self._text(url if url.startswith(('http://', 'https://')) or not environment
                             else self._base(environment) + ('' if url.startswith('/') else '/') + url)
        mode = draft.get('body_mode') or 'json'
        request = ImportedRequest(title=title, method=draft.get('method') or 'GET', url=address.partition('?')[0],
                                  folder=folder, headers=self._rows(draft.get('headers')),
                                  query=self._rows(draft.get('query')),
                                  path_params={k: self._text(v) for k, v in (draft.get('path_params') or {}).items()},
                                  body_mode=mode, auth=self._auth(draft.get('auth'), environment),
                                  assertions=list(draft.get('assertions') or []),
                                  variables={r['key']: self._text(r.get('value')) for r in draft.get('variables') or []
                                             if r.get('key') and r.get('on', True)}, description=docs or '')
        if mode in ('json', 'text', 'xml'):
            request.body = self._text(draft.get('body') or '')
            if mode == 'json' and not request.body.strip():
                request.body_mode = 'none'
        elif mode in ('form', 'multipart'):
            request.body = self._rows(draft.get('body_fields'))
            request.files = {r['key']: (r.get('file') or {}).get('filename') or r['key']
                             for r in draft.get('body_fields') or [] if r.get('file')}
        elif mode == 'graphql':
            graphql = draft.get('graphql') or {}
            request.body = {'query': self._text(graphql.get('query')), 'variables': self._text(graphql.get('variables'))}
        self._add(request)

    def add_technical(self, title: str, folder: str, technical: dict, environment: dict | None,
                      docs: str = '') -> None:
        """An API test of the project: its technical step (mappings, the body by kind)."""
        path = technical.get('path') or '/'
        disabled, descriptions = technical.get('disabled') or {}, technical.get('descriptions') or {}
        mode = technical.get('body_mode') or 'json'
        request = ImportedRequest(
            title=title, method=technical.get('method') or 'GET', folder=folder,
            url=self._text((self._base(environment) if environment else '') + path.partition('?')[0]),
            headers=self._from_mapping(technical.get('headers'), disabled.get('headers'), descriptions.get('headers')),
            query=self._from_mapping(technical.get('query'), disabled.get('query'), descriptions.get('query')),
            path_params={k: self._text(v) for k, v in (technical.get('path_params') or {}).items()},
            body_mode=mode, auth=self._auth(technical.get('auth'), environment),
            assertions=list(technical.get('assertions') or []),
            variables={k: self._text(v) for k, v in (technical.get('variables') or {}).items()}, description=docs or '')
        body = technical.get('body')
        if mode == 'json':
            request.body = self._text(json.dumps(body, indent=2, ensure_ascii=False)) if body is not None else ''
            if body is None:
                request.body_mode = 'none'
        elif mode in ('text', 'xml'):
            request.body = self._text(body or '')
        elif mode == 'form':
            request.body = self._from_mapping(body or {})
        elif mode == 'multipart':
            request.body = [Row(p['name'], self._text(p.get('value', ''))) for p in body or []]
            request.files = {p['name']: p.get('filename') or p['name'] for p in body or [] if p.get('attachment_id')}
        elif mode == 'graphql':
            body = body or {}
            variables = body.get('variables')
            request.body = {'query': self._text(body.get('query')),
                            'variables': self._text(json.dumps(variables, indent=2, ensure_ascii=False)) if variables else ''}
        self._add(request)

    def _add(self, request: ImportedRequest) -> None:
        if request.files:
            self.collection.warn(f'«{request.title}»: los archivos de multipart no viajan; quedan como partes de archivo '
                                 'sin contenido')
        if request.variables:
            for key, value in request.variables.items():   # neither client has a request's own variables in common
                self.collection.variables.setdefault(key, value)
        self.collection.requests.append(request)

    # ------------------------------------------------------------------ writing

    def _finish(self) -> ImportedCollection:
        collection = self.collection
        names = _base_names(self._environments)
        for request in collection.requests:
            for environment_id, name in names.items():
                request.url = request.url.replace(_MARK.format(environment_id), '{{' + name + '}}')
        variables = {i: {names[i]: e.get('base_url') or '', **{k: self._text(v) for k, v in (e.get('variables') or {}).items()}}
                     for i, e in self._environments.items()}      # first: they may name secrets too
        for environment_id, environment in self._environments.items():
            found = ImportedEnvironment(name=environment.get('name') or 'Ambiente', variables=variables[environment_id])
            for name in sorted(self._secrets):
                found.variables.setdefault(name, '')
                found.secret.add(name)
            collection.environments.append(found)
        if self._secrets and not self._environments:
            for name in sorted(self._secrets):
                collection.variables.setdefault(name, '')
                collection.secret.add(name)
        if self._secrets:
            collection.warn('Las credenciales van como variables sin valor (' + ', '.join(sorted(self._secrets))
                            + '): complétalas en el otro cliente')
        return collection

    def write(self, fmt: str) -> tuple[str, str, bytes]:
        """(file name, media type, content)."""
        collection = self._finish()
        name = re.sub(r'[\\/:*?"<>|]+', '-', collection.title).strip() or 'coleccion'
        if fmt == 'postman':
            document = json.dumps(postman_writer.write(collection), indent=2, ensure_ascii=False).encode('utf-8')
            if not collection.environments:
                return f'{name}.postman_collection.json', 'application/json', document
            files = {f'{name}.postman_collection.json': document}
            for environment in collection.environments:
                files[f'{environment.name}.postman_environment.json'] = json.dumps(
                    postman_writer.environment(environment), indent=2, ensure_ascii=False).encode('utf-8')
            return f'{name} (Postman).zip', 'application/zip', _zip(files)
        if fmt == 'bruno':
            return f'{name} (Bruno).zip', 'application/zip', _zip(
                {path: text.encode('utf-8') for path, text in bruno_writer.write(collection).items()})
        raise ValueError(f'Formato no admitido: {fmt}')


def _base_names(environments: dict) -> dict[str, str]:
    """baseUrl when every request goes to one environment; one per environment otherwise, so that choosing one in
    the other client never sends a request to another's service."""
    if len(environments) <= 1:
        return {i: 'baseUrl' for i in environments}
    names, taken = {}, set()
    for environment_id, environment in environments.items():
        slug = re.sub(r'[^A-Za-z0-9]+', '_', environment.get('name') or '').strip('_') or environment_id[:8]
        name, n = f'baseUrl_{slug}', 2
        while name in taken:
            name, n = f'baseUrl_{slug}_{n}', n + 1
        taken.add(name)
        names[environment_id] = name
    return names


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    return buffer.getvalue()
