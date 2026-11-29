"""Reading a contract (or any page's text) from the network (CR-6), moved from the v1 `core` as it was: a direct
link, a GitHub page or a Swagger UI/Redoc/docs page (the contract is looked up from it), with size limits. Whoever
calls it may pass its own HTTP client, or a factory for one."""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

import httpx

from feid_quality.platform.http.client import http_client as _httpx_client

from ..application.openapi import (MAX_SPEC_BYTES, MAX_SPEC_FETCHES, SPEC_GUESSES, _rank_links, looks_like_openapi,
                                   normalize_spec_url, spec_links_in_page)


def fetch_openapi(url, client=None, client_factory=_httpx_client):
    """Downloads a contract from a direct link, a GitHub page, or a Swagger UI/Redoc/docs page (the contract is looked up from it).
    Returns {'raw', 'source_url', 'tried'}; raises ValueError listing what was tried."""
    start = normalize_spec_url(url)
    parsed = urlparse(start)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('URL inválida: debe empezar por http:// o https://')
    own = client is None
    client = client or client_factory(timeout=20, follow_redirects=True, trust_env=False, headers={'User-Agent': 'local-test-workspace', 'Accept': 'application/json, application/yaml, text/html;q=0.8, */*;q=0.5'})
    tried = []

    def get(target):
        if len(tried) >= MAX_SPEC_FETCHES:
            return None
        tried.append(target)
        try:
            with client.stream('GET', target) as response:
                if response.status_code >= 400:
                    return None
                body = b''
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_SPEC_BYTES:
                        raise ValueError('El contrato supera 10 MB')
                return body.decode('utf-8', 'replace')
        except httpx.HTTPError:
            return None
    try:
        first = get(start)
        if first is not None and looks_like_openapi(first):
            return {'raw': first, 'source_url': start, 'tried': tried}
        links, scripts = spec_links_in_page(first or '', start)                       # a 404 on the typed address (e.g. an API root) still allows the well-known paths
        for script in scripts[:3]:
            body = get(script)
            if body:
                more, _ = spec_links_in_page(body, script)
                links += [m for m in more if m not in links]
        links = _rank_links(links, start)
        origin = f'{parsed.scheme}://{parsed.netloc}'
        base = start.rstrip('/') + '/'
        guesses = [urljoin(origin + '/', g) for g in SPEC_GUESSES] + [urljoin(base, g) for g in SPEC_GUESSES[:4]]
        for candidate in links + [g for g in guesses if g not in links]:
            body = get(candidate)
            if body and looks_like_openapi(body):
                return {'raw': body, 'source_url': candidate, 'tried': tried}
        if first is None:
            raise ValueError(f'No se encontró un contrato en {start}: la dirección no responde con contenido y tampoco las rutas habituales ({len(tried)} probadas). '
                             '¿Está el servicio levantado? Si conoces la URL exacta del contrato, pégala.')
        raise ValueError(f'La dirección no es un contrato OpenAPI/Swagger y no encontré uno enlazado desde la página. Probé {len(tried)} dirección(es); '
                         'pega la URL directa del archivo (.json/.yaml) o súbelo.')
    finally:
        if own:
            client.close()


MAX_URL_TEXT_BYTES = 2_000_000


def _html_to_text(html):
    """Liviano a propósito: saca <script>/<style>, tags y entidades comunes, colapsa espacios — alcanza para
    darle al modelo texto legible de una página, no reemplaza un parser HTML completo."""
    html = re.sub(r'<(script|style)\b[^>]*>.*?</\1>', ' ', html, flags=re.I | re.S)
    html = re.sub(r'<[^>]+>', ' ', html)
    for entity, char in (('&nbsp;', ' '), ('&amp;', '&'), ('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'), ('&#39;', "'")):
        html = html.replace(entity, char)
    return re.sub(r'\s+', ' ', html).strip()


def fetch_url_text(url, client=None, client_factory=_httpx_client):
    """Trae el texto visible de UNA URL cualquiera (HTML limpiado de tags, o el cuerpo tal cual si ya es texto
    plano/markdown) — para «importar desde una URL» en Especificación. Mismo cliente y mismo espíritu de límites
    que fetch_openapi, pero sin su búsqueda de contrato: una sola petición, a la URL dada tal cual."""
    url = (url or '').strip()
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('URL inválida: debe empezar por http:// o https://')
    own = client is None
    client = client or client_factory(timeout=20, follow_redirects=True, trust_env=False,
                                     headers={'User-Agent': 'local-test-workspace', 'Accept': 'text/html,text/plain,text/markdown;q=0.9,*/*;q=0.5'})
    try:
        try:
            with client.stream('GET', url) as response:
                if response.status_code >= 400:
                    raise ValueError(f'La URL respondió HTTP {response.status_code}')
                content_type = response.headers.get('content-type', '')
                body = b''
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_URL_TEXT_BYTES:
                        raise ValueError(f'La página supera el límite de {MAX_URL_TEXT_BYTES // 1_000_000} MB.')
                text = body.decode('utf-8', 'replace')
        except httpx.HTTPError as exc:
            raise ValueError(f'No se pudo traer la URL: {exc}') from exc
    finally:
        if own:
            client.close()
    if 'html' in content_type or text.lstrip().startswith('<'):
        text = _html_to_text(text)
    if not text.strip():
        raise ValueError('La URL no devolvió texto para importar.')
    return text.strip()
