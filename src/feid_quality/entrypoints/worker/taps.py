"""The taps running in this app (CR-16): each one a proxy that hands every exchange to `exploration.taps.record`, as
the person who started it. What is running lives in memory: a tap stops with the app."""
from __future__ import annotations

import dataclasses
from typing import Callable

from feid_quality.platform.http.recording_proxy import RecordingProxy


class TapWorker:
    def __init__(self) -> None:
        self._running: dict[str, RecordingProxy] = {}

    def start(self, tap: dict, record: Callable[[dict], object]) -> None:
        """`tap`: as `exploration.taps.list` answers it; `record(payload)`: that capability, bound to the person."""
        if tap['id'] in self._running:
            return
        try:
            self._running[tap['id']] = RecordingProxy(
                tap['name'], tap['listen_port'], tap['target'],
                lambda exchange: record({'tap_id': tap['id'], **dataclasses.asdict(exchange)}))
        except OSError as exc:
            raise ValueError(f'No se pudo abrir el puerto {tap["listen_port"]}: {exc}') from exc

    def stop(self, tap_id: str) -> None:
        proxy = self._running.pop(tap_id, None)
        if proxy is not None:
            proxy.close()

    def running(self, tap_id: str) -> bool:
        return tap_id in self._running

    def calls(self, tap_id: str) -> int:
        proxy = self._running.get(tap_id)
        return proxy.calls if proxy else 0


taps = TapWorker()
