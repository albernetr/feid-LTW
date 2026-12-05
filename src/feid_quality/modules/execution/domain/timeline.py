"""Where the time of a request went (WB-13), hop by hop: connecting (DNS and TCP), TLS, sending, waiting for the first
byte and downloading. From the events of the HTTP client as they happen; a connection that was reused has no
connecting or TLS of its own."""
from __future__ import annotations

PHASES = (('connect', 'connection.connect_tcp', 'Conexión (DNS + TCP)'),
          ('tls', 'connection.start_tls', 'TLS'),
          ('send', 'http11.send_request_headers', 'Envío'),          # headers and body, together
          ('send_body', 'http11.send_request_body', None),
          ('wait', 'http11.receive_response_headers', 'Espera (primer byte)'),
          ('download', 'http11.receive_response_body', 'Descarga'))
LABELS = {key: label for key, _, label in PHASES if label}
_BY_EVENT = {event: key for key, event, _ in PHASES}
_HTTP2 = {'http2.send_request_headers': 'send', 'http2.send_request_body': 'send_body',
          'http2.receive_response_headers': 'wait', 'http2.receive_response_body': 'download'}


class Tracer:
    """Collects (event, moment) and makes one row per request sent (a hop of a redirect is another)."""

    def __init__(self, clock) -> None:
        self._clock = clock
        self._hops: list[dict] = []
        self._open: dict[str, float] = {}

    def __call__(self, name: str, info: dict) -> None:
        base, _, stage = name.rpartition('.')
        key = _BY_EVENT.get(base) or _HTTP2.get(base)
        if key is None:
            return
        now = self._clock()
        if stage == 'started':
            if key in ('connect', 'send') and (not self._hops or 'send' in self._hops[-1]['ms']):
                self._hops.append({'ms': {}, 'start': now, 'reused': key == 'send'})
            elif not self._hops:
                self._hops.append({'ms': {}, 'start': now, 'reused': False})
            self._open[key] = now
        elif stage in ('complete', 'failed') and key in self._open:
            elapsed = (now - self._open.pop(key)) * 1000
            phases = self._hops[-1]['ms']
            target = 'send' if key == 'send_body' else key
            phases[target] = round(phases.get(target, 0) + elapsed, 2)

    def rows(self) -> list[dict]:
        """[{reused, phases: {connect?, tls?, send, wait, download}, total_ms}] in order."""
        out = []
        for hop in self._hops:
            phases = {k: hop['ms'][k] for k in ('connect', 'tls', 'send', 'wait', 'download') if k in hop['ms']}
            out.append({'reused': hop['reused'], 'phases': phases, 'total_ms': round(sum(phases.values()), 2)})
        return out
