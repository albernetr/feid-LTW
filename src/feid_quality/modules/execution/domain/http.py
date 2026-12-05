"""What an HTTP engine sends and gets back, independent of the client library that carries it."""
from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

__all__ = ['Headers', 'HttpRequest', 'HttpResponse', 'TransportFailure']


class Headers(Mapping[str, str]):
    """Case-insensitive, read-only header map that keeps the names as received."""

    def __init__(self, items: Mapping[str, str] | list[tuple[str, str]] | None = None) -> None:
        pairs = list(items.items()) if isinstance(items, Mapping) else list(items or [])
        self._items = {}
        for name, value in pairs:
            key = name.lower()
            self._items[key] = (name, f'{self._items[key][1]}, {value}' if key in self._items else value)

    def __getitem__(self, name: str) -> str:
        return self._items[name.lower()][1]

    def __iter__(self) -> Iterator[str]:
        return (name for name, _ in self._items.values())

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.lower() in self._items


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    headers: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)
    body: Any = None             # sent according to body_mode (JSON when not None, by default)
    timeout: float = 20
    follow_redirects: bool = False   # off: what is tested is exactly what the target answers
    body_mode: str = 'json'      # json · text · xml · form · multipart · graphql · none
    cookies: tuple | None = None # a cookie jar to send from and keep in (WB-14): None, none at all


@dataclass(frozen=True)
class HttpResponse:
    status_code: int
    headers: Headers
    text: str
    elapsed_ms: float                # the whole exchange, every redirect included
    redirects: tuple = ()            # each hop that was followed: {method, url, status, location, elapsed_ms}
    final_url: str = ''              # where the answer came from, when redirects were followed
    timeline: tuple = ()             # where the time went, hop by hop (WB-13): {reused, phases, total_ms}
    cookies: tuple | None = None     # the jar after the exchange, when one was sent (WB-14)
    cookies_sent: tuple = ()         # the names of the cookies that went

    def json(self):
        return json.loads(self.text)


class TransportFailure(ConnectionError):
    """The request never got an HTTP answer (connection, TLS, timeout). `kind` keeps the name of the original
    error, which is language-independent, unlike the operating system's message."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
