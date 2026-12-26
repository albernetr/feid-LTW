"""Running tests: one request, flows that cross modules, suites, tokens, schedules and the variables of each run."""
import base64
import datetime as dt
import json
import sys

import pytest

STATUS = lambda code: {'type': 'status', 'expected': code}      # noqa: E731
LOGIN = {'body': {'user': 'qa', 'password': 'qa-pass'}, 'extract': [{'name': 'token', 'source': 'json', 'path': '$.token'}]}
BEARER = {'headers': {'Authorization': 'Bearer {{token}}'}}


# --------------------------------------------------------------------------- one test

def test_a_request_passes_or_says_what_failed(project, sample_app):
    env = project.environment(sample_app.url)
    good = project.http('salud', 'GET', '/health', STATUS(200), {'type': 'json_equals', 'path': '$.status', 'expected': 'ok'},
                        environment=env)
    bad = project.http('sin permiso', 'GET', '/api/items', STATUS(200), environment=env)
    assert project.run(good)['status'] == 'passed'
    record = project.run(bad)
    assert record['status'] == 'failed'
    failure = project('execution.failure.get', record_id=record['id'])['failure']
    assert failure['format'] == 'ltw.failure/1' and failure['diagnosis']['category'] == 'auth' and failure['response']['status'] == 401


def test_a_missing_variable_stops_before_sending(project, sample_app):
    env = project.environment(sample_app.url)
    record = project.run(project.http('x', 'GET', '/health/{{nada}}', environment=env))
    assert record['status'] != 'passed' and 'nada' in json.dumps(record, ensure_ascii=False)


def test_a_secret_is_used_and_never_kept(project, call, sample_app, installation):
    call('governance.secrets.store', name='CLAVE', value='tok-abc123')
    env = project.environment(sample_app.url, auth={'type': 'bearer', 'secret': 'CLAVE'})
    record = project.run(project.http('items', 'GET', '/api/items', STATUS(200), environment=env))
    assert record['status'] == 'passed' and 'tok-abc123' not in json.dumps(record)
    with installation.runtime.engine.connect() as connection:
        for table in ('test_executions', 'step_executions', 'audit_events', 'evaluations'):
            rows = connection.exec_driver_sql(f'SELECT * FROM {table}').fetchall()
            assert 'tok-abc123' not in repr(rows), table


def test_variables_are_fresh_and_the_persons_win(project, sample_app):
    env = project.environment(sample_app.url, variables={'name': 'del ambiente'})
    test = project.http('x', 'POST', '/api/login', environment=env,
                        body={'id': '{{uuid}}', 'name': '{{name}}', 'n': '{{seq}}'})
    project('execution.tests.run', implementation_id=test)
    project('execution.tests.run', implementation_id=test)
    sent = [e['steps'][0]['request']['body'] for e in project('execution.executions.list', implementation_id=test)['executions']]
    assert len({s['id'] for s in sent}) == 2 and {s['name'] for s in sent} == {'del ambiente'}
    assert sorted(int(s['n']) for s in sent) == [1, 2]


# --------------------------------------------------------------------------- flows

@pytest.fixture
def order(project, sample_app, second_app):
    """Signing in to one module and ordering in another one."""
    identity, orders = project.environment(sample_app.url, 'identidad'), project.environment(second_app.url, 'pedidos')
    login = project.http('login', 'POST', '/api/login', STATUS(200), environment=identity, **LOGIN)
    create = project.http('crear', 'POST', '/api/items', STATUS(201), {'type': 'json_equals', 'path': '$.name', 'expected': 'qa'},
                          environment=orders, body={})
    enrich = [{'action': 'set', 'target': 'headers', 'path': 'Authorization',
               'source': {'type': 'template', 'value': 'Bearer {{@login:$.token}}'}},
              {'action': 'set', 'target': 'body', 'path': '$.name', 'source': {'type': 'step', 'step': 'login', 'path': '$.user.name'}}]
    return {'login': login, 'create': create, 'identity': identity, 'orders': orders, 'enrich': enrich}


def test_what_one_module_answers_enriches_the_request_to_another(project, order, second_app):
    flow = project.flow('pedido', {'alias': 'login', 'implementation_id': order['login']},
                        {'alias': 'crear', 'implementation_id': order['create'], 'environment_id': order['orders'],
                         'enrich': order['enrich']}, environment=order['identity'])
    run, executions = project.run_target('WORKFLOW', flow)
    assert run['outcome'] == 'PASSED' and [e['outcome'] for e in executions] == ['PASSED', 'PASSED']
    assert second_app.server.items[-1]['name'] == 'qa'


def test_a_value_that_is_not_there_stops_the_step_without_sending(project, order, second_app):
    enrich = [{**order['enrich'][1], 'source': {'type': 'step', 'step': 'login', 'path': '$.no.existe'}}]
    flow = project.flow('pedido', {'alias': 'login', 'implementation_id': order['login']},
                        {'alias': 'crear', 'implementation_id': order['create'], 'environment_id': order['orders'],
                         'enrich': enrich}, environment=order['identity'])
    before = len(second_app.server.items)
    run, executions = project.run_target('WORKFLOW', flow)
    assert run['outcome'] != 'PASSED' and executions[1]['outcome'] == 'ERROR' and len(second_app.server.items) == before


def test_a_rule_only_looks_back(project, order, refused):
    with refused('VALIDATION_ERROR'):
        project.flow('pedido', {'alias': 'crear', 'implementation_id': order['create'], 'enrich': order['enrich']},
                     {'alias': 'login', 'implementation_id': order['login']}, environment=order['identity'])


def test_a_flow_stops_or_goes_on_and_tries_again(project, sample_app):
    env = project.environment(sample_app.url)
    bad, good = (project.http(t, 'GET', p, STATUS(200), environment=env) for t, p in (('mal', '/no'), ('bien', '/health')))
    steps = ({'alias': 'a', 'implementation_id': bad}, {'alias': 'b', 'implementation_id': good})
    halted, stopped = project.run_target('WORKFLOW', project.flow('para', *steps, environment=env, on_failure='STOP'))
    assert [e['outcome'] for e in stopped] == ['FAILED'] and [s['status'] for s in halted['summary']['case_runs']] == ['failed', 'skipped']
    run, followed = project.run_target('WORKFLOW', project.flow('sigue', *steps, environment=env, retries=1))
    assert followed[-1]['outcome'] == 'PASSED' and run['outcome'] == 'FAILED'
    assert [s['attempts'] for s in run['summary']['case_runs']] == [2, 1]


def test_the_steps_share_what_was_extracted_and_only_some_may_run_again(project, sample_app):
    env = project.environment(sample_app.url)
    login = project.http('login', 'POST', '/api/login', STATUS(200), environment=env, **LOGIN)
    items = project.http('items', 'GET', '/api/items', STATUS(200), environment=env, **BEARER)
    flow = project.flow('f', {'alias': 'login', 'implementation_id': login}, {'alias': 'items', 'implementation_id': items},
                        environment=env)
    run, executions = project.run_target('WORKFLOW', flow)
    assert run['outcome'] == 'PASSED' and len(executions) == 2
    _, again = project.run_target('WORKFLOW', flow, only_aliases=['login'])
    assert [e['outcome'] for e in again].count('PASSED') >= 1


def test_a_run_can_be_cancelled(project, sample_app):
    env = project.environment(sample_app.url)
    test = project.http('x', 'GET', '/health', STATUS(200), environment=env)
    flow = project.flow('f', *({'alias': f's{i}', 'implementation_id': test} for i in range(4)), environment=env)
    run = project('execution.runs.start', target_type='WORKFLOW', target_id=flow)['run']
    state = project('execution.runs.cancel', run_id=run['id'])
    while not state['done']:
        state = project('execution.runs.advance', run_id=run['id'])
    assert state['run']['outcome'] == 'CANCELLED'


def test_a_suite_runs_flows_and_loose_tests_and_keeps_who_asked(project, sample_app):
    env = project.environment(sample_app.url)
    test = project.http('x', 'GET', '/health', STATUS(200), environment=env)
    flow = project.flow('f', {'alias': 'a', 'implementation_id': test}, environment=env)
    suite = project('test_design.suites.create', title='S', environment_id=env, members=[
        {'member_type': 'WORKFLOW', 'member_id': flow}, {'member_type': 'IMPLEMENTATION', 'member_id': test}])['suite']['id']
    run, _ = project.run_target('SUITE', suite)
    assert run['outcome'] == 'PASSED' and run['requested_by'] == 'local'
    entries = [e['kind'] for e in project('execution.history.list')['entries']]
    assert 'suite_group' in entries


# --------------------------------------------------------------------------- data of each run

def test_a_dataset_feeds_a_draw_kept_by_every_step(project, sample_app):
    people = project('execution.datasets.create', name='personas', columns=['name'], rows=[{'values': {'name': n}} for n in ('Ana', 'Beto', 'Caro')])['dataset']['id']
    env = project.environment(sample_app.url)
    test = project.http('x', 'POST', '/api/login', environment=env, body={'user': '{{draw:persona.name}}'})
    flow = project.flow('f', {'alias': 'a', 'implementation_id': test}, {'alias': 'b', 'implementation_id': test}, environment=env,
                        draws=[{'alias': 'persona', 'dataset_id': people}])
    _, executions = project.run_target('WORKFLOW', flow)
    sent = {json.dumps(e['steps'][0]['request']['body']) for e in executions}
    assert len(sent) == 1 and any(n in sent.copy().pop() for n in ('Ana', 'Beto', 'Caro'))
    variants = project('materialization.workflows.variants', workflow_id=flow, count=2)['workflows']
    assert len(variants) == 2 and not any(v['draws'] for v in variants)


def test_datasets_come_from_files(call):
    read = lambda name, text: call('execution.datasets.read_file', filename=name,      # noqa: E731
                                   content_base64=base64.b64encode(text.encode()).decode())
    assert read('a.csv', 'nombre,edad\nAna,3\n')['rows'] == [{'nombre': 'Ana', 'edad': '3'}]
    assert read('a.json', '[{"x": 1}]')['columns'] == ['x']
    assert len(read('a.txt', 'uno\ndos\n')['rows']) == 2


def test_a_named_sequence_goes_on(project, refused):
    project('projects.sequences.create', name='factura', next_value=7, step=2, format='FAC-{n:04}')
    assert [project('projects.sequences.take', name='factura')['value'] for _ in range(2)] == ['FAC-0007', 'FAC-0009']
    with refused('CONFLICT'):
        project('projects.sequences.create', name='FACTURA')


# --------------------------------------------------------------------------- tokens

def _token_environment(project, sample_app, **token):
    return project('execution.environments.configure', configuration={
        'name': 'api', 'base_url': sample_app.url, 'auth_type': 'bearer', 'secret': 'TOKEN_API', 'token': token})['environment']['id']


def test_a_token_is_obtained_when_it_is_missing_or_refused(project, call, sample_app):
    env = _token_environment(project, sample_app, mode='http', url=f'{sample_app.url}/api/login', method='POST',
                             body=LOGIN['body'], token_path='$.token')
    test = project.http('items', 'GET', '/api/items', STATUS(200), environment=env)
    assert project.run(test)['status'] == 'passed'
    call('governance.secrets.store', name='TOKEN_API', value='vencido')
    assert project.run(test)['status'] == 'passed'


def test_a_token_may_come_from_a_command_that_says_why_it_failed(project, sample_app, refused):
    env = _token_environment(project, sample_app, mode='command', command=f'"{sys.executable}" -c "print(\'tok-abc123\')"')
    assert project('execution.environments.obtain_token', environment_id=env)['ends_with'] in 'tok-abc123'
    assert project.run(project.http('items', 'GET', '/api/items', STATUS(200), environment=env))['status'] == 'passed'


# --------------------------------------------------------------------------- schedules

def test_the_scheduler_takes_what_is_due_and_says_how_it_went(project, installation, sample_app):
    from feid_quality.entrypoints.worker.scheduler import run_due
    env = project.environment(sample_app.url)
    flow = project.flow('f', {'alias': 'a', 'implementation_id': project.http('x', 'GET', '/health', STATUS(200), environment=env)},
                        environment=env)
    past = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat()
    project('execution.schedules.create', workflow_id=flow, frequency='interval', interval_minutes=60, next_run_at=past)
    run_due(installation.scheduler)
    found = project('execution.schedules.list')['schedules'][0]
    assert found['last_outcome'] and found['next_run_at'] > past
    record = project('execution.history.list')['entries'][0]
    assert record['executed_by'] == 'scheduler'


def test_only_one_scheduler_serves_an_installation(home):
    from feid_quality.bootstrap.scheduler import scheduler_lock
    home.mkdir(exist_ok=True)
    one, other = scheduler_lock(home), scheduler_lock(home)
    one.acquire()
    with pytest.raises(RuntimeError):
        other.acquire()
    one.release()


def test_the_workbench_filter_shows_the_part_of_an_answer_at_a_json_path(call):
    body = '{"items": [{"id": 1, "name": "Acme"}, {"id": 2, "name": "Beta"}], "total": 2}'
    assert call('execution.responses.query', body=body, path='$.items[0].name') == \
        {'found': True, 'value': 'Acme', 'problem': None}
    assert call('execution.responses.query', body=body, path='$.items[*].id')['value'] == [1, 2]
    missing = call('execution.responses.query', body=body, path='$.nada')
    assert not missing['found'] and 'nada' in missing['problem']
    assert call('execution.responses.query', body='<html/>', path='$.a')['problem'] == 'La respuesta no es JSON'


def test_a_redirect_is_followed_only_when_asked_and_every_hop_is_kept(project, sample_app):
    env = project.environment(sample_app.url)
    stays = project.run(project.http('no sigue', 'GET', '/go', STATUS(302), environment=env))
    assert stays['status'] == 'passed' and stays['http_status'] == 302 and not stays['response'].get('redirects')
    follows = project.http('sigue', 'GET', '/go', STATUS(200), environment=env, follow_redirects=True)
    record = project.run(follows)
    assert record['status'] == 'passed' and record['http_status'] == 200
    hops = record['response']['redirects']
    assert [(h['status'], h['location']) for h in hops] == [(302, '/health')] and hops[0]['url'].endswith('/go')
    assert record['response']['final_url'].endswith('/health')
    failure = project('execution.failure.get', record_id=project.run(project.http(
        'sigue y falla', 'GET', '/go', STATUS(201), environment=env, follow_redirects=True))['id'])['failure']
    assert failure['response']['redirects'] and ' -L ' in failure['repro']['curl']
    assert 'Redirecciones seguidas' in failure['brief_markdown']
    endless = project.run(project.http('bucle', 'GET', '/loop', STATUS(200), environment=env, follow_redirects=True))
    assert endless['status'] == 'error' and 'redirecciones' in endless['error']


def test_a_path_parameter_fills_its_segment_or_stops_before_sending(project, call, sample_app):
    env = project.environment(sample_app.url)
    filled = project.run(project.http('uno', 'GET', '/api/items/:item', STATUS(401), environment=env,
                                      path_params={'item': '{{elegido}}'}, variables={'elegido': '7'}))
    assert filled['request']['url'].endswith('/api/items/7')
    empty = project.run(project.http('sin valor', 'GET', '/api/items/:item', STATUS(401), environment=env))
    assert empty['status'] == 'error' and 'item' in empty['error'] and not empty['request']
    found = call('execution.requests.placeholders', request={'url': 'http://x.test/users/:id/orders/:order'})
    assert found['path_parameters'] == ['id', 'order']


@pytest.fixture
def self_signed(tmp_path):
    """An HTTPS server whose certificate nobody trusts, as a test server with its own certificate."""
    import datetime as _dt
    import ssl
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1')])
    now = _dt.datetime.now(_dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now).not_valid_after(now + _dt.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    (tmp_path / 'c.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / 'k.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')
    server = HTTPServer(('127.0.0.1', 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / 'c.pem', tmp_path / 'k.pem')
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'https://127.0.0.1:{server.server_address[1]}'
    server.shutdown()


def test_a_certificate_is_checked_unless_a_request_says_otherwise_and_then_it_is_told(project, self_signed):
    env = project.environment(self_signed)
    checked = project.run(project.http('verifica', 'GET', '/salud', STATUS(200), environment=env))
    assert checked['status'] == 'error' and checked['network_error']
    unchecked = project.http('sin verificar', 'GET', '/salud', STATUS(201), environment=env, verify_tls=False)
    record = project.run(unchecked)
    assert record['http_status'] == 200 and record['request']['verify_tls'] is False
    failure = project('execution.failure.get', record_id=record['id'])['failure']
    assert ' -k ' in failure['repro']['curl'] and 'TLS sin verificar' in failure['brief_markdown']


@pytest.mark.parametrize('mode, body, sent_type, arrives', [
    ('text', 'hola {{quien}}', 'text/plain', 'hola mundo'),
    ('xml', '<a>{{quien}}</a>', 'application/xml', '<a>mundo</a>'),
    ('form', {'nombre': '{{quien}}', 'n': '1'}, 'application/x-www-form-urlencoded', 'nombre=mundo'),
    ('multipart', [{'name': 'nombre', 'value': '{{quien}}'}], 'multipart/form-data', 'name="nombre"'),
    ('graphql', {'query': 'query { yo }', 'variables': {'q': '{{quien}}'}}, 'application/json', '"variables":{"q":"mundo"}'),
    ('none', None, '', ''),
])
def test_each_kind_of_body_arrives_as_it_should(project, sample_app, mode, body, sent_type, arrives):
    env = project.environment(sample_app.url)
    record = project.run(project.http(f'cuerpo {mode}', 'POST', '/echo', STATUS(200), environment=env,
                                      body_mode=mode, body=body, variables={'quien': 'mundo'}))
    assert record['response'], record.get('error')
    echoed = json.loads(record['response']['body'])
    assert echoed['content_type'].startswith(sent_type) and arrives in echoed['body']
    assert record['request'].get('body_mode') == mode


def test_a_multipart_file_is_kept_in_the_project_and_sent_by_its_reference(project, sample_app):
    """WB-5b: the test keeps only the file's reference; the engine sends its content, within the limits."""
    env = project.environment(sample_app.url)
    file = project('materialization.attachments.upload', filename='saludo.txt', content_type='text/plain',
                   content_base64=base64.b64encode(b'hola archivo').decode())
    sent = project.run(project.http('con archivo', 'POST', '/echo', STATUS(200), environment=env, body_mode='multipart',
                                    body=[{'name': 'nota', 'value': 'x'}, {'name': 'doc', **file}]))
    echoed = json.loads(sent['response']['body'])['body']
    assert 'filename="saludo.txt"' in echoed and 'hola archivo' in echoed
    assert 'hola archivo' not in json.dumps(sent['request'])          # the history keeps the reference only

    gone = project.run(project.http('sin archivo', 'POST', '/echo', STATUS(200), environment=env, body_mode='multipart',
                                    body=[{'name': 'doc', 'attachment_id': 'no-existe', 'filename': 'x.txt'}]))
    assert gone['status'] == 'error' and 'ya no existe' in gone['error']

    project('governance.limits.set', attachment_mb=0.1, request_mb=0.1)
    with pytest.raises(Exception, match='límite'):
        project('materialization.attachments.upload', filename='grande.bin',
                content_base64=base64.b64encode(b'x' * 200_000).decode())
    small = project('materialization.attachments.upload', filename='a.bin',
                    content_base64=base64.b64encode(b'x' * 90_000).decode())
    over = project.run(project.http('pesada', 'POST', '/echo', STATUS(200), environment=env, body_mode='multipart',
                                    body=[{'name': 'a', **small}, {'name': 'b', **small}]))
    assert over['status'] == 'error' and 'límite' in over['error']
    assert project('governance.limits.set', attachment_mb=5, request_mb=20) == {'attachment_mb': 5, 'request_mb': 20}


@pytest.mark.parametrize('auth, path', [
    ({'type': 'basic', 'username': 'qa', 'secret': 'QA_PASS'}, '/basic'),
    ({'type': 'api_key', 'secret': 'QA_TOKEN', 'header': 'api_key', 'in': 'query'}, '/key'),
    ({'type': 'api_key', 'secret': 'QA_TOKEN'}, '/key'),
    ({'type': 'oauth2', 'token_url': '{{base}}/oauth/token', 'client_id': 'ltw', 'client_secret': 'QA_CLIENT'},
     '/api/items'),
    ({'type': 'oauth2', 'grant': 'password', 'token_url': '{{base}}/oauth/token', 'client_id': 'ltw',
      'client_secret': 'QA_CLIENT', 'client_auth': 'header', 'username': 'qa', 'secret': 'QA_PASS'}, '/api/items'),
])
def test_a_request_authenticates_by_itself_and_no_value_stays(project, call, sample_app, auth, path):
    """WB-6: the request's own authentication wins over its environment's; secrets and tokens never stay."""
    for name, value in (('QA_PASS', 'qa-pass'), ('QA_TOKEN', 'tok-abc123'), ('QA_CLIENT', 's3cret')):
        call('governance.secrets.store', name=name, value=value)
    env = project.environment(sample_app.url, variables={'base': sample_app.url})
    record = project.run(project.http('con auth', 'GET', path, STATUS(200), environment=env, auth=auth))
    assert record['status'] == 'passed', record.get('error') or record['response']
    stored = json.dumps(record)
    assert not any(value in stored for value in ('qa-pass', 'tok-abc123', 's3cret'))
    assert 'de la petición' in record['request']['auth']


def test_a_request_inherits_its_environments_authentication_unless_it_says_none(project, call, sample_app):
    call('governance.secrets.store', name='QA_TOKEN', value='tok-abc123')
    env = project.environment(sample_app.url, auth={'type': 'bearer', 'secret': 'QA_TOKEN'})
    assert project.run(project.http('hereda', 'GET', '/api/items', STATUS(200), environment=env))['status'] == 'passed'
    alone = project.run(project.http('sin', 'GET', '/api/items', STATUS(200), environment=env, auth={'type': 'none'}))
    assert alone['http_status'] == 401
    with pytest.raises(Exception, match='usuario'):
        project.http('mal', 'GET', '/basic', STATUS(200), environment=env, auth={'type': 'basic', 'secret': 'X'})


def test_an_environment_authenticates_with_basic_as_a_request_does(project, call, sample_app):
    call('governance.secrets.store', name='QA_PASS', value='qa-pass')
    env = project('execution.environments.configure', configuration={
        'name': 'basic', 'base_url': sample_app.url, 'auth_type': 'basic', 'secret': 'QA_PASS',
        'auth_details': {'username': 'qa'}})['environment']
    assert env['auth'] == {'type': 'basic', 'username': 'qa', 'secret': 'QA_PASS'}
    form = project('execution.environments.form', environment_id=env['id'])['configuration']
    assert form['auth_type'] == 'basic' and form['auth_details'] == {'username': 'qa'}
    record = project.run(project.http('hereda basic', 'GET', '/basic', STATUS(200), environment=env['id']))
    assert record['status'] == 'passed' and 'del ambiente' in record['request']['auth']


@pytest.mark.parametrize('language', ['python', 'curl', 'javascript'])
def test_the_code_of_a_request_runs_and_never_carries_a_secret(project, call, sample_app, tmp_path, language):
    """WB-12: the code is the request the bench sends (variables, path parameters, authentication); the secret is
    read from an environment variable of its name. Run as generated."""
    import os
    import shutil
    import subprocess
    tool = {'python': sys.executable, 'curl': shutil.which('curl'), 'javascript': shutil.which('node')}[language]
    if not tool:
        pytest.skip(f'{language} no está en esta máquina')
    call('governance.secrets.store', name='CODE_TOKEN', value='tok-abc123')
    env = project.environment(sample_app.url, variables={'coleccion': 'items'})
    request = {'name': 'código', 'method': 'GET', 'scheme': 'http', 'url': '/api/{{coleccion}}/:id',
               'environment_id': env, 'path_params': {'id': '1'}, 'auth': {'type': 'bearer', 'secret': 'CODE_TOKEN'}}
    found = project('execution.requests.code', request=request, language=language)
    assert 'tok-abc123' not in found['code'] and 'CODE_TOKEN' in found['code']
    assert '/api/items/1' in found['code']
    source = tmp_path / {'python': 'r.py', 'curl': 'r.sh', 'javascript': 'r.mjs'}[language]
    source.write_text(found['code'], encoding='utf-8')
    command = {'python': [tool, str(source)], 'javascript': [tool, str(source)],
               'curl': [shutil.which('bash') or 'bash', str(source)]}[language]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60,
                          env={**os.environ, 'CODE_TOKEN': 'tok-abc123'})
    output = done.stdout + done.stderr
    assert ('Acme' in output) and (language == 'curl' or output.startswith('200')), output


def test_where_the_time_of_a_request_went_is_kept_hop_by_hop(project, sample_app, self_signed):
    """WB-13: connecting, TLS, sending, waiting for the first byte and downloading — per hop of a followed redirect —
    in the history, the evidence and the brief."""
    env = project.environment(sample_app.url)
    record = project.run(project.http('sigue', 'GET', '/go', STATUS(201), environment=env, follow_redirects=True))
    first, last = record['response']['timeline']
    assert first['status'] == 302 and last['status'] == 200 and last['url'].endswith('/health')
    assert {'connect', 'send', 'wait', 'download'} <= set(first['phases']) and first['total_ms'] > 0
    failure = project('execution.failure.get', record_id=record['id'])['failure']
    assert failure['response']['timeline'] and 'espera del primer byte' in failure['brief_markdown']
    secure = project.run(project.http('tls', 'GET', '/salud', STATUS(200), environment=project.environment(self_signed),
                                      verify_tls=False))
    assert 'tls' in secure['response']['timeline'][0]['phases']


def test_the_bench_keeps_its_cookies_by_environment_and_a_run_that_counts_does_not(project, call, sample_app):
    """WB-14: what the service sets is sent next time from the bench; it can be seen, changed and cleared; its value
    never stays in the history; a test run outside the bench starts clean."""
    env = project.environment(sample_app.url)

    def send(path):
        request = {'name': path, 'method': 'GET', 'scheme': 'http', 'url': path, 'environment_id': env}
        return call('execution.requests.send', {'request': request}, project.id)['result']
    send('/set-cookie')
    jar = project('execution.cookies.get', environment_id=env)
    assert [(c['name'], c['value']) for c in jar['cookies']] == [('session', 'qa-token')]
    seen = send('/whoami')
    assert 'session=' in seen['body'] and 'qa-token' not in seen['body']     # it went; its value never stays
    history = call('exploration.records.list', {}, project.id)
    assert 'qa-token' not in json.dumps(history)

    project('execution.cookies.put', environment_id=env, cookies=[{'name': 'session', 'value': 'otra'}])
    assert 'session=' in send('/whoami')['body']
    saved = project.http('quién', 'GET', '/whoami', STATUS(200), environment=env)
    assert 'ninguna' in project.run(saved)['response']['body']          # a run that counts starts clean
    project('execution.cookies.put', environment_id=env, cookies=[])
    assert 'ninguna' in send('/whoami')['body']


@pytest.fixture
def mutual_tls(tmp_path):
    """An HTTPS server that only answers whoever shows a client certificate signed by its CA; that certificate, as
    PEM files and as a .pfx with a password."""
    import datetime as _dt
    import ssl
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID
    now = _dt.datetime.now(_dt.timezone.utc)

    def issue(name, key, issuer, issuer_key, ca=False):
        builder = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
                   .issuer_name(issuer).public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now).not_valid_after(now + _dt.timedelta(days=1)))
        if ca:
            builder = builder.add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        return builder.sign(issuer_key, hashes.SHA256())
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM)                                       # noqa: E731
    private = lambda k: k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,  # noqa: E731
                                        serialization.NoEncryption())
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'LTW test CA')])
    ca = issue('LTW test CA', ca_key, ca_name, ca_key, ca=True)
    server_key, client_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    server = issue('127.0.0.1', server_key, ca_name, ca_key)
    client = issue('ltw-client', client_key, ca_name, ca_key)
    for name, content in (('ca.pem', pem(ca)), ('server.pem', pem(server)), ('server.key', private(server_key)),
                          ('client.pem', pem(client)), ('client.key', private(client_key))):
        (tmp_path / name).write_bytes(content)
    (tmp_path / 'client.pfx').write_bytes(pkcs12.serialize_key_and_certificates(
        b'ltw', client_key, client, None, serialization.BestAvailableEncryption(b'clave-pfx')))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            who = self.connection.getpeercert()['subject'][0][0][1]
            raw = json.dumps({'client': who}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    httpd = HTTPServer(('127.0.0.1', 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / 'server.pem', tmp_path / 'server.key')
    context.load_verify_locations(tmp_path / 'ca.pem')
    context.verify_mode = ssl.CERT_REQUIRED
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f'https://127.0.0.1:{httpd.server_address[1]}', tmp_path
    httpd.shutdown()


@pytest.mark.parametrize('form', ['files', 'pem', 'pfx'])
def test_an_environment_reaches_a_service_that_asks_for_a_client_certificate(project, call, mutual_tls, form):
    """WB-16: the certificate is named by a secret (its path, or the PEM itself; a .pfx with its password)."""
    url, folder = mutual_tls
    secrets = {'files': {'CLIENT_CERT': str(folder / 'client.pem'), 'CLIENT_KEY': str(folder / 'client.key')},
               'pem': {'CLIENT_CERT': (folder / 'client.pem').read_text(), 'CLIENT_KEY': (folder / 'client.key').read_text()},
               'pfx': {'CLIENT_CERT': str(folder / 'client.pfx'), 'CLIENT_CERT_PASS': 'clave-pfx'}}[form]
    for name, value in secrets.items():
        call('governance.secrets.store', name=name, value=value)
    connection = {'client_cert': 'CLIENT_CERT', **({'client_key': 'CLIENT_KEY'} if 'CLIENT_KEY' in secrets else {}),
                  **({'client_cert_password': 'CLIENT_CERT_PASS'} if form == 'pfx' else {})}
    env = project('execution.environments.configure', configuration={
        'name': f'mtls {form}', 'base_url': url, 'connection': connection})['environment']['id']
    without = project.run(project.http('sin', 'GET', '/', STATUS(200), environment=project.environment(url),
                                       verify_tls=False))
    assert without['status'] == 'error'                                    # it asks for a certificate
    record = project.run(project.http('con', 'GET', '/', STATUS(200), environment=env, verify_tls=False))
    assert record['status'] == 'passed', record.get('error')
    assert 'ltw-client' in record['response']['body'] and record['request']['client_certificate'] is True
    assert 'BEGIN' not in json.dumps(record)


def test_an_environment_goes_through_its_proxy(project, call):
    """WB-16: its requests go through the proxy, with its user; the password is a secret and never stays."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Proxy(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            raw = json.dumps({'via': 'proxy', 'target': self.path,
                              'auth': self.headers.get('Proxy-Authorization', '')}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    proxy = ThreadingHTTPServer(('127.0.0.1', 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        call('governance.secrets.store', name='PROXY_PASS', value='clave-proxy')
        env = project('execution.environments.configure', configuration={
            'name': 'con proxy', 'base_url': 'http://servicio.interno:8080', 'connection': {
                'proxy_url': f'http://127.0.0.1:{proxy.server_address[1]}', 'proxy_username': 'qa',
                'proxy_password': 'PROXY_PASS'}})['environment']['id']
        record = project.run(project.http('por el proxy', 'GET', '/salud', STATUS(200), environment=env))
        body = json.loads(record['response']['body'])
        assert body['via'] == 'proxy' and body['target'] == 'http://servicio.interno:8080/salud'
        assert body['auth'].startswith('Basic ') and record['request']['proxy'].startswith('http://127.0.0.1:')
        assert 'clave-proxy' not in json.dumps(record)
        failure = project('execution.failure.get', record_id=project.run(project.http(
            'falla por el proxy', 'GET', '/salud', STATUS(201), environment=env))['id'])['failure']
        assert '--proxy' in failure['repro']['curl'] and 'por el proxy' in failure['brief_markdown']
    finally:
        proxy.shutdown()
