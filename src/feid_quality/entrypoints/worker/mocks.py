"""The mocks running in this app (WB-23): each one a server that asks `exploration.mocks.respond` what to answer, as the
person who started it. What is running lives in memory: a mock stops with the app."""
from __future__ import annotations

from typing import Callable

from feid_quality.platform.http.mock_server import MockServer

STATUS_HEADER = 'x-mock-status'     # the only header that changes what a mock answers; the others never leave the server


class MockWorker:
    def __init__(self) -> None:
        self._running: dict[str, MockServer] = {}

    def start(self, mock: dict, respond: Callable[[dict], dict]) -> None:
        """`mock`: as `exploration.mocks.list` answers it; `respond(payload)`: that capability, bound to the person."""
        if mock['id'] in self._running:
            return

        def answer(method: str, path: str, query: str, headers: dict, body: str) -> tuple[int, str, str, str]:
            found = respond({'mock_id': mock['id'], 'method': method, 'path': path + (f'?{query}' if query else ''),
                             'headers': {k: v for k, v in headers.items() if k == STATUS_HEADER}})
            return found['status'], found['content_type'], found['body'], found['source']
        try:
            self._running[mock['id']] = MockServer(mock['name'], mock['listen_port'], answer)
        except OSError as exc:
            raise ValueError(f'No se pudo abrir el puerto {mock["listen_port"]}: {exc}') from exc

    def stop(self, mock_id: str) -> None:
        server = self._running.pop(mock_id, None)
        if server is not None:
            server.close()

    def running(self, mock_id: str) -> bool:
        return mock_id in self._running

    def calls(self, mock_id: str) -> dict[str, int]:
        server = self._running.get(mock_id)
        return dict(server.calls) if server else {}


mocks = MockWorker()
