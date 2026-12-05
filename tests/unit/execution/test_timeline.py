"""WB-13: one row per request sent; a reused connection has no connecting or TLS of its own."""
from feid_quality.modules.execution.domain.timeline import Tracer


def test_each_hop_has_its_phases_and_a_reused_connection_says_so():
    moments = iter(x / 1000 for x in range(0, 100, 5))
    tracer = Tracer(lambda: next(moments))
    for event in ('connection.connect_tcp.started', 'connection.connect_tcp.complete',
                  'connection.start_tls.started', 'connection.start_tls.complete',
                  'http11.send_request_headers.started', 'http11.send_request_headers.complete',
                  'http11.receive_response_headers.started', 'http11.receive_response_headers.complete',
                  'http11.receive_response_body.started', 'http11.receive_response_body.complete',
                  # the second request goes on the same connection
                  'http11.send_request_headers.started', 'http11.send_request_headers.complete',
                  'http11.receive_response_headers.started', 'http11.receive_response_headers.complete'):
        tracer(event, {})
    first, second = tracer.rows()
    assert set(first['phases']) == {'connect', 'tls', 'send', 'wait', 'download'} and not first['reused']
    assert set(second['phases']) == {'send', 'wait'} and second['reused']
    assert first['phases']['connect'] == 5.0 and first['total_ms'] == 25.0
