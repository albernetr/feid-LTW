"""Browser tests with a real Chromium against the sample application, and the driver that goes through MCP."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

L = lambda by, **spec: {'by': by, **spec}      # noqa: E731
GO = lambda url: {'action': 'navigate', 'url': url}      # noqa: E731
LOGIN = [GO('/login'), {'action': 'fill', 'locator': L('label', value='Usuario'), 'value': 'qa'},
         {'action': 'fill', 'locator': L('label', value='Contraseña'), 'value': 'qa-pass'},
         {'action': 'click', 'locator': L('role', role='button', name='Entrar')},
         {'action': 'assert_text', 'locator': L('testid', value='msg'), 'expected': 'Bienvenido qa'}]


@pytest.fixture
def env(project, sample_app):
    pytest.importorskip('playwright')
    return project.environment(sample_app.url)


def test_a_browser_test_passes_and_keeps_its_evidence(project, env):
    record = project.run(project.ui('entrar', *LOGIN, environment=env, record_step_screenshots=True, record_video=True))
    assert record['status'] == 'passed', record['error']
    kinds = {e['kind'] for e in project('execution.executions.list')['executions'][0]['evidence']}
    assert {'SCREENSHOT', 'VIDEO'} <= kinds


def test_a_browser_test_that_fails_keeps_its_trace(project, env):
    steps = [*LOGIN[:-1], {**LOGIN[-1], 'expected': 'Otra cosa'}]
    record = project.run(project.ui('entrar', *steps, environment=env, timeout_ms=1500))
    assert record['status'] == 'failed' and 'Otra cosa' in record['error']
    assert 'TRACE' in {e['kind'] for e in project('execution.executions.list')['executions'][0]['evidence']}


def test_it_never_leaves_the_hosts_of_the_environment(project, env):
    record = project.run(project.ui('fuera', GO('http://example.org/'), environment=env))
    assert record['status'] != 'passed' and 'host autorizado' in record['error']


def test_a_locator_reaches_inside_a_frame(project, env):
    steps = [GO('/con-iframe'), {'action': 'fill', 'locator': L('label', value='Campo interno', frame='#caja'), 'value': 'x'},
             {'action': 'assert_value', 'locator': L('testid', value='campo-interno', frame='#caja'), 'expected': 'x'}]
    assert project.run(project.ui('marco', *steps, environment=env))['status'] == 'passed'


def test_what_codegen_recorded_becomes_steps(call):
    out = call('materialization.ui_steps.from_codegen', script='''
page.goto("http://x/login")
page.get_by_label("Usuario").fill("qa")
page.get_by_role("button", name="Entrar").click()
page.mouse.wheel(0, 100)
''')
    assert [s['action'] for s in out['steps']] == ['navigate', 'fill', 'click'] and out['unsupported']


# --------------------------------------------------------------------------- through MCP

class FakeMcp(BaseHTTPRequestHandler):
    """Speaks the protocol and answers the tools from `server.answers`."""

    def log_message(self, *_):
        pass

    def _send(self, body, session=None):
        raw = f'event: message\ndata: {json.dumps(body)}\n\n'.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(raw)))
        if session:
            self.send_header('Mcp-Session-Id', session)
        self.end_headers()
        self.wfile.write(raw)

    def do_DELETE(self):
        self.server.ended.append(self.headers['Mcp-Session-Id'])
        self._send({})

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if asked['method'] == 'initialize':
            return self._send({'jsonrpc': '2.0', 'id': asked['id'], 'result': {'protocolVersion': '2024-11-05'}}, 's1')
        if 'id' not in asked:
            return self._send({})
        name, arguments = asked['params']['name'], asked['params']['arguments']
        self.server.called.append((name, arguments))
        self._send({'jsonrpc': '2.0', 'id': asked['id'], 'result': self.server.answer(name, arguments)})


@pytest.fixture
def mcp():
    server = ThreadingHTTPServer(('127.0.0.1', 0), FakeMcp)
    server.called, server.ended, server.url = [], [], 'http://127.0.0.1:8788/'

    def answer(name, arguments):
        if name == 'browser_take_screenshot':
            return {'content': [{'type': 'image', 'data': 'iVBORw0KGgo='}]}
        if 'location.href' in arguments.get('function', ''):
            return {'content': [{'type': 'text', 'text': f'### Result\n{json.dumps(server.url)}\n'}]}
        if name == 'browser_evaluate':
            return {'content': [{'type': 'text', 'text': '### Result\n"Hecho Ana"\n'}]}
        if 'No está' in json.dumps(arguments, ensure_ascii=False):
            return {'isError': True, 'content': [{'type': 'text', 'text': 'Error: "x" does not match any elements.'}]}
        return {'content': [{'type': 'text', 'text': 'ok'}]}
    server.answer = answer
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def through_mcp(mcp, tmp_path, *steps):
    from feid_quality.modules.execution.api import McpDriver
    record = {'steps': []}
    McpDriver(lambda: tmp_path).run('e', list(steps), 'http://127.0.0.1:8788', {'127.0.0.1'}, {'timeout_ms': 300},
                                    {'ui_mcp_port': mcp.server_port}, record)
    return record


def test_the_mcp_driver_uses_playwright_locators_and_ends_its_session(mcp, tmp_path):
    record = through_mcp(mcp, tmp_path, GO('/'), {'action': 'fill', 'locator': L('label', value='Di "hola"'), 'value': 'Ana'},
                         {'action': 'click', 'locator': L('role', role='button', name='Guardar', exact=True, frame='#f', first=True)},
                         {'action': 'assert_text', 'locator': L('testid', value='out'), 'expected': 'Hecho'})
    assert record['status'] == 'passed', record
    targets = [a['target'] for _, a in mcp.called if 'target' in a]
    assert targets == ['getByLabel("Di \\"hola\\"")',
                       'frameLocator("#f").getByRole("button", { name: "Guardar", exact: true }).first()', 'getByTestId("out")']
    assert (tmp_path / 'e.png').exists() and mcp.ended == ['s1']


def test_the_mcp_driver_does_nothing_outside_the_hosts(mcp, tmp_path):
    mcp.url = 'http://otro.sitio/'
    record = through_mcp(mcp, tmp_path, {'action': 'click', 'locator': L('text', value='Pagar')})
    assert record['status'] == 'failed' and 'fuera del host' in record['error']
    assert 'browser_click' not in [name for name, _ in mcp.called]


def test_the_mcp_driver_says_what_it_did_not_find(mcp, tmp_path):
    record = through_mcp(mcp, tmp_path, GO('/'), {'action': 'click', 'locator': L('text', value='No está')})
    assert record['status'] == 'failed' and record['steps'][-1]['passed'] is False and 'does not match' in record['error']


def test_without_a_bridge_it_says_how_to_open_it(project, sample_app):
    env = project('execution.environments.configure', configuration={
        'name': 'x', 'base_url': sample_app.url, 'session_mode': 'mcp', 'bridge_port': 8939})['environment']['id']
    record = project.run(project.ui('x', GO('/login'), environment=env))
    assert record['status'] != 'passed' and 'ábrelo primero desde Ambientes' in record['error']
