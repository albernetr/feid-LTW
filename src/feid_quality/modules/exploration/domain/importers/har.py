"""HAR 1.2 (what a browser's network panel or a proxy saves): the calls to services, without what a page loads
(documents, scripts, styles, images, fonts) and without what the browser adds by itself. A repeated call to the
same operation is imported once. Credentials seen in the traffic become secrets to create."""
from __future__ import annotations

from urllib.parse import urlsplit

from .model import MAX_ITEMS, ImportedCollection, ImportedRequest, Row

_ASSETS = ('image/', 'font/', 'text/css', 'text/html', 'javascript', 'video/', 'audio/')
_RESOURCES = ('xhr', 'fetch')
# what the browser adds by itself: noise in a test
_BROWSER = {'accept-encoding', 'accept-language', 'cache-control', 'connection', 'content-length', 'host', 'origin',
            'pragma', 'priority', 'referer', 'user-agent', 'dnt', 'te', 'upgrade-insecure-requests', 'cookie'}


def looks_like(data) -> bool:
    return isinstance(data, dict) and isinstance(data.get('log'), dict) and isinstance(data['log'].get('entries'), list)


def _is_call(entry: dict) -> bool:
    kind = entry.get('_resourceType')
    if kind:
        return kind in _RESOURCES
    mime = ((entry.get('response') or {}).get('content') or {}).get('mimeType') or ''
    return not any(mime.startswith(a) or a in mime for a in _ASSETS)


def parse(data: dict, sensitive_headers=()) -> ImportedCollection:
    entries = [e for e in data['log']['entries'] if isinstance(e, dict) and isinstance(e.get('request'), dict)]
    collection = ImportedCollection(format='HAR', title='Tráfico importado')
    seen, skipped, repeated = set(), 0, 0
    for entry in entries:
        raw = entry['request']
        url = str(raw.get('url') or '')
        if not url.startswith(('http://', 'https://')) or not _is_call(entry):
            skipped += 1
            continue
        parts = urlsplit(url)
        method = str(raw.get('method') or 'GET').upper()
        key = (method, parts.scheme, parts.netloc, parts.path)
        if key in seen:
            repeated += 1
            continue
        seen.add(key)
        if len(collection.requests) >= MAX_ITEMS:
            collection.warn(f'Se importan las primeras {MAX_ITEMS} llamadas')
            break
        request = ImportedRequest(title=f'{method} {parts.path or "/"}', method=method,
                                  url=f'{parts.scheme}://{parts.netloc}{parts.path or "/"}', folder=parts.netloc,
                                  query=[Row(str(q.get('name')), str(q.get('value') or ''))
                                         for q in raw.get('queryString') or [] if isinstance(q, dict) and q.get('name')])
        for header in raw.get('headers') or []:
            name = str((header or {}).get('name') or '')
            lowered = name.lower()
            if not name or name.startswith(':') or lowered in _BROWSER or lowered.startswith('sec-'):
                continue
            value = str(header.get('value') or '')
            if lowered in sensitive_headers:
                value = '{{secret:' + collection.credential(value, parts.netloc, name) + '}}'
            request.headers.append(Row(name, value))
        post = raw.get('postData') or {}
        mime = (post.get('mimeType') or '').split(';')[0].strip()
        if not post:
            request.body_mode = 'none'
        elif mime == 'application/x-www-form-urlencoded' and post.get('params'):
            request.body_mode = 'form'
            request.body = [Row(str(p.get('name')), str(p.get('value') or '')) for p in post['params'] if p.get('name')]
        elif mime == 'multipart/form-data':
            request.body_mode = 'multipart'
            request.body = [Row(str(p.get('name')), '' if p.get('fileName') else str(p.get('value') or ''))
                            for p in post.get('params') or [] if p.get('name')]
            if any(p.get('fileName') for p in post.get('params') or []):
                collection.warn(f'«{request.title}»: los archivos enviados no vienen en el HAR; adjúntalos en el banco')
        else:
            request.body_mode = 'json' if 'json' in mime else 'xml' if 'xml' in mime else 'text'
            request.body = str(post.get('text') or '')
        for header in request.headers:
            if header.key.lower() == 'content-type' and request.body_mode in ('form', 'multipart'):
                header.on = False      # the client writes it with its boundary
        collection.requests.append(request)
    if skipped:
        collection.warn(f'{skipped} entradas no eran llamadas a servicios (páginas, scripts, estilos, imágenes): no se '
                        'importan')
    if repeated:
        collection.warn(f'{repeated} llamadas repetidas a la misma operación se importan una sola vez')
    return collection
