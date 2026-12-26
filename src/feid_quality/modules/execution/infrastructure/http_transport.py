"""`HttpTransport` over httpx, with the platform client (operating system trust store)."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx

from feid_quality.platform.http.client import http_client

from ..domain.http import Headers, HttpRequest, HttpResponse, TransportFailure
from ..domain.timeline import Tracer
from .client_tls import tls_context

MAX_REDIRECTS = 10      # as the usual clients do; more is a loop or a misconfiguration


CONTENT_TYPES = {'text': 'text/plain; charset=utf-8', 'xml': 'application/xml; charset=utf-8'}


def _payload(request: HttpRequest) -> dict:
    """What httpx takes for the body of each kind (it sets the Content-Type of a form and of multipart itself)."""
    body, mode = request.body, request.body_mode
    if body is None or mode == 'none':
        return {}
    if mode in CONTENT_TYPES:
        if not any(k.lower() == 'content-type' for k in request.headers):
            request.headers['Content-Type'] = CONTENT_TYPES[mode]
        return {'content': str(body).encode('utf-8')}
    if mode == 'form':
        return {'data': {k: str(v) for k, v in body.items()}}
    if mode == 'multipart':
        # a text field goes as (None, value); a file, as (filename, content, content type) — its content is resolved
        # by the engine before sending (the test keeps only a reference to it)
        parts = []
        for part in body:
            file = part.get('file')
            parts.append((part['name'], (file['filename'], file['content'], file['content_type']) if file
                          else (None, str(part.get('value', '')))))
        return {'files': parts}
    return {'json': body}      # json and graphql ({query, variables})


def _jar(cookies) -> httpx.Cookies:
    jar = httpx.Cookies()
    for cookie in cookies:
        jar.set(cookie['name'], cookie.get('value', ''), domain=cookie.get('domain') or '', path=cookie.get('path') or '/')
    return jar


def _listed(cookies: httpx.Cookies) -> tuple:
    return tuple({'name': c.name, 'value': c.value or '', 'domain': c.domain, 'path': c.path,
                  'expires': c.expires, 'secure': bool(c.secure)} for c in cookies.jar)


def _sent(exchanges) -> tuple:
    """The names of the cookies each request carried (from its Cookie header), without repeating."""
    names = []
    for exchange in exchanges:
        for pair in exchange.request.headers.get('cookie', '').split(';'):
            name = pair.split('=', 1)[0].strip()
            if name and name not in names:
                names.append(name)
    return tuple(names)


class _Sender:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def send(self, request: HttpRequest) -> HttpResponse:
        tracer = Tracer(time.perf_counter)     # where the time goes, hop by hop (a redirect keeps the extension)
        if request.cookies is not None:       # the jar of the bench (WB-14): sent by domain, kept with what comes back
            self._client.cookies = _jar(request.cookies)
        try:
            response = self._client.request(request.method, request.url, headers=request.headers,
                                            params=request.query, follow_redirects=request.follow_redirects,
                                            extensions={'trace': tracer}, **_payload(request))
        except httpx.TooManyRedirects as exc:
            raise TransportFailure('TooManyRedirects', f'Más de {MAX_REDIRECTS} redirecciones seguidas: {exc}') from exc
        except httpx.TransportError as exc:
            raise TransportFailure(type(exc).__name__, str(exc)) from exc
        # every hop is kept: following a redirect never hides it (httpx drops Authorization on a change of origin)
        rows = tracer.rows()
        for row, sent in zip(rows, [*response.history, response]):
            row.update(method=sent.request.method, url=str(sent.request.url), status=sent.status_code)
        hops = tuple({'method': hop.request.method, 'url': str(hop.request.url), 'status': hop.status_code,
                      'location': hop.headers.get('location', ''),
                      'elapsed_ms': round(hop.elapsed.total_seconds() * 1000, 2)} for hop in response.history)
        elapsed = response.elapsed.total_seconds() * 1000 + sum(hop['elapsed_ms'] for hop in hops)
        return HttpResponse(status_code=response.status_code, headers=Headers(response.headers.multi_items()),
                            text=response.text, elapsed_ms=elapsed, redirects=hops,
                            final_url=str(response.url) if hops else '', timeline=tuple(rows),
                            cookies=_listed(self._client.cookies) if request.cookies is not None else None,
                            cookies_sent=_sent([*response.history, response]))


class HttpxTransport:
    """No proxy settings from the environment, and redirects followed only when a request asks for it (and then
    every hop is reported): what is tested is exactly the target."""

    def __init__(self, client_factory: Callable[..., httpx.Client] = http_client) -> None:
        self._factory = client_factory

    @contextmanager
    def session(self, timeout: float, verify: bool = True, connection: dict | None = None) -> Iterator[_Sender]:
        """`verify=False` only when a request asks for it: its certificate is not checked (and it is reported).
        `connection`: its environment's client certificate {cert, key, password} and proxy {url, username, password}."""
        connection = connection or {}
        extra = {}
        if connection.get('cert') is not None or not verify:
            extra['verify'] = tls_context(verify, connection.get('cert'))
        if connection.get('proxy'):
            proxy = connection['proxy']
            auth = (proxy['username'], proxy.get('password') or '') if proxy.get('username') else None
            extra['proxy'] = httpx.Proxy(proxy['url'], auth=auth)
        try:
            client = self._factory(timeout=timeout, follow_redirects=False, trust_env=False, max_redirects=MAX_REDIRECTS,
                                   **extra)
        except httpx.TransportError as exc:
            raise TransportFailure(type(exc).__name__, str(exc)) from exc
        with client:
            yield _Sender(client)
