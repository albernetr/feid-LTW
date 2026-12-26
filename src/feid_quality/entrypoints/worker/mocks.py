"""The mocks running in this app (WB-23): each one a server that asks `exploration.mocks.respond` what to answer, as the
person who started it. What is running lives in memory, and so does how many times each route answered (what a scenario's
steps go by): a mock stops with the app, and its counts can be started over."""
from __future__ import annotations

import threading
from typing import Callable

from feid_quality.platform.http.mock_server import MockServer

NEVER_SEEN = ('authorization', 'proxy-authorization', 'cookie', 'set-cookie')   # credentials never go further than this server


class MockWorker:
    def __init__(self) -> None:
        self._running: dict[str, MockServer] = {}
        self._counts: dict[str, dict[str, int]] = {}
        self._lock = threading.Lock()

    def start(self, mock: dict, respond: Callable[[dict], dict]) -> None:
        """`mock`: as `exploration.mocks.list` answers it; `respond(payload)`: that capability, bound to the person."""
        if mock['id'] in self._running:
            return
        counts = self._counts[mock['id']] = {}

        def answer(method: str, path: str, query: str, headers: dict, body: str) -> tuple[int, str, str, str, int]:
            with self._lock:
                before = dict(counts)
            found = respond({'mock_id': mock['id'], 'method': method, 'path': path + (f'?{query}' if query else ''),
                             'headers': {k: v for k, v in headers.items() if k not in NEVER_SEEN}, 'body': body[:100_000], 'counts': before})
            if found['route']:
                with self._lock:
                    counts[found['route']] = counts.get(found['route'], 0) + 1
            return found['status'], found['content_type'], found['body'], found['source'], found['delay_ms']
        try:
            self._running[mock['id']] = MockServer(mock['name'], mock['listen_port'], answer)
        except OSError as exc:
            self._counts.pop(mock['id'], None)
            raise ValueError(f'No se pudo abrir el puerto {mock["listen_port"]}: {exc}') from exc

    def stop(self, mock_id: str) -> None:
        server = self._running.pop(mock_id, None)
        self._counts.pop(mock_id, None)
        if server is not None:
            server.close()

    def restart_counts(self, mock_id: str) -> None:
        """The scenarios begin again from their first step."""
        with self._lock:
            self._counts.get(mock_id, {}).clear()

    def running(self, mock_id: str) -> bool:
        return mock_id in self._running

    def calls(self, mock_id: str) -> dict[str, int]:
        server = self._running.get(mock_id)
        return dict(server.calls) if server else {}


mocks = MockWorker()
