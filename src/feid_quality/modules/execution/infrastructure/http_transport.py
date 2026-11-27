"""`HttpTransport` over httpx, with the platform client (operating system trust store)."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx

from feid_quality.platform.http.client import http_client

from ..domain.http import Headers, HttpRequest, HttpResponse, TransportFailure


class _Sender:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def send(self, request: HttpRequest) -> HttpResponse:
        try:
            response = self._client.request(request.method, request.url, headers=request.headers,
                                            json=request.body if request.body is not None else None,
                                            params=request.query)
        except httpx.TransportError as exc:
            raise TransportFailure(type(exc).__name__, str(exc)) from exc
        return HttpResponse(status_code=response.status_code, headers=Headers(response.headers.multi_items()),
                            text=response.text, elapsed_ms=response.elapsed.total_seconds() * 1000)


class HttpxTransport:
    """No redirects followed and no proxy settings from the environment: what is tested is exactly the target."""

    def __init__(self, client_factory: Callable[..., httpx.Client] = http_client) -> None:
        self._factory = client_factory

    @contextmanager
    def session(self, timeout: float) -> Iterator[_Sender]:
        try:
            client = self._factory(timeout=timeout, follow_redirects=False, trust_env=False)
        except httpx.TransportError as exc:
            raise TransportFailure(type(exc).__name__, str(exc)) from exc
        with client:
            yield _Sender(client)
