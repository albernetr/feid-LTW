"""Exploring: contracts, the Observador, conversations with a bot, and what is kept of a try that does not count."""
import json
import socket

import httpx
import pytest

from sample_app.fixture_api import FixtureAPI, SPEC_V1, SPEC_V2

OK = {'type': 'status', 'expected': 200}


# --------------------------------------------------------------------------- contracts

@pytest.fixture
def component(project):
    with FixtureAPI() as api:
        env = project.environment(api.url)
        item = project('test_items.components.register', name='API', environment_ids=[env])['item']
        project('test_items.components.contract.attach', test_item_id=item['id'], raw=json.dumps(SPEC_V1))
        yield {'id': item['id'], 'env': env, 'api': api}


def test_a_contract_is_read_with_its_references_and_refused_when_it_is_not_one(project, call, refused):
    item = project('test_items.components.register', name='API')['item']
    with refused('VALIDATION_ERROR'):
        project('test_items.components.contract.attach', test_item_id=item['id'], raw='{"hola": 1}')
    with refused('VALIDATION_ERROR'):
        project('test_items.components.contract.attach', test_item_id=item['id'], raw=json.dumps({
            'openapi': '3.0.0', 'info': {'title': 'x', 'version': '1'},
            'paths': {'/a': {'get': {'responses': {'200': {'$ref': 'http://otro.sitio/x.json'}}}}}}))
    project('test_items.components.contract.attach', test_item_id=item['id'], raw=json.dumps(SPEC_V1))
    found = project('test_items.components.get', test_item_id=item['id'])['item']
    assert {(o['method'], o['path']) for o in found['definition']['operations']} == {
        ('GET', p) for p in ('/datasets', '/datasets/{dataset_id}', '/ping', '/broken')}


def test_exploring_a_contract_only_reads_and_tells_what_does_not_match(project, component):
    where = {'test_item_id': component['id'], 'environment_id': component['env']}
    plan = project('exploration.contract.plan', **where)
    results = [project('exploration.contract.probe', **where, entry=e) for e in plan['ready']]
    by_path = {r['operation']['path']: r['classification'] for r in results}
    assert by_path['/ping'] == 'passed' and by_path['/datasets/{dataset_id}'] == 'passed' and by_path['/broken'] != 'passed'
    saved = project('exploration.contract.save', **where, tests=[r['test'] for r in results])
    again = project('exploration.contract.save', **where, tests=[r['test'] for r in results])
    assert saved['saved'] == again['saved'] == len(project('materialization.implementations.list')['implementations'])
    assert '/broken' in project('exploration.contract.report', test_item_id=component['id'], results=[
        {k: r[k] for k in ('operation', 'classification', 'http_status', 'error')} for r in results])['markdown']


def test_a_newer_contract_replaces_the_operations(project, component):
    project('test_items.components.contract.attach', test_item_id=component['id'], raw=json.dumps(SPEC_V2))
    operations = project('test_items.components.get', test_item_id=component['id'])['item']['definition']['operations']
    assert len(operations) == 4 and any('tenant_id' in json.dumps(o) for o in operations)


# --------------------------------------------------------------------------- the Observador

def test_what_goes_through_a_tap_is_learnt_masked_and_its_changes_seen(project, refused):
    with refused('VALIDATION_ERROR'):
        project('exploration.taps.create', name='mal', listen_port=80, target='no-es-url')
    tap = project('exploration.taps.create', name='pedidos', listen_port=project('exploration.taps.list')['suggested_port'],
                  target='http://127.0.0.1:1')['tap']

    def seen(body, path='/api/items/7'):
        return project('exploration.taps.record', tap_id=tap['id'], method='GET', path=path, status=200,
                       response_text=json.dumps(body), duration_ms=1)['interface_id']
    one = seen({'id': 7, 'email': 'ana@acme.com', 'password': 'super-secreta'})
    assert seen({'id': 8, 'email': 'beto@acme.com', 'password': 'x'}, '/api/items/8') == one      # the same interface
    found = project('exploration.interfaces.get', interface_id=one)['interface']
    assert 'super-secreta' not in json.dumps(found)
    project('exploration.interfaces.set_baseline', interface_id=one)
    seen({'id': 'ocho'})
    after = project('exploration.interfaces.get', interface_id=one)['interface']
    assert after['drift'] and len(project('exploration.interfaces.list')['interfaces']) == 1


def test_the_recording_proxy_answers_as_its_target(project, sample_app):
    from feid_quality.platform.http.recording_proxy import RecordingProxy
    heard = []
    with socket.socket() as free:
        free.bind(('127.0.0.1', 0))
        port = free.getsockname()[1]
    proxy = RecordingProxy('x', port, sample_app.url, heard.append)
    try:
        answer = httpx.get(f'http://127.0.0.1:{port}/health', trust_env=False)
    finally:
        proxy.close()
    assert answer.status_code == 200 and answer.json() == {'status': 'ok'} and len(heard) == 1


def test_a_mock_answers_from_what_was_pinned_then_observed_then_the_contract(project, component, refused):
    from feid_quality.platform.http.mock_server import MockServer

    def ask(mock_id, method, path, **headers):
        return project('exploration.mocks.respond', mock_id=mock_id, method=method, path=path, headers=headers)
    with refused('VALIDATION_ERROR'):       # a component without a contract has nothing to answer with
        bare = project('test_items.components.register', name='Sin contrato')['item']
        project('exploration.mocks.create', name='vacío', listen_port=9391, test_item_id=bare['id'])
    mock = project('exploration.mocks.create', name='demo', listen_port=9391, test_item_id=component['id'])['mock']
    with refused('CONFLICT'):               # one port, one thing: the taps count too
        project('exploration.taps.create', name='t', listen_port=9391, target='http://127.0.0.1:1')
    first = ask(mock['id'], 'GET', '/datasets/DST-0001')
    assert first['source'] == 'contract' and first['status'] == 200 and 'dataset' in json.loads(first['body'])
    assert ask(mock['id'], 'GET', '/nada')['status'] == 404 and ask(mock['id'], 'GET', '/datasets/x', **{'x-mock-status': '500'})['status'] == 400
    tap = project('exploration.taps.create', name='observado', listen_port=9392, target='http://127.0.0.1:1',
                  test_item_id=component['id'])['tap']
    project('exploration.taps.record', tap_id=tap['id'], method='GET', path='/datasets/DST-0002', status=200,
            response_text=json.dumps({'dataset': {'id': 'DST-0002', 'name': 'clientes', 'rows': 5}}), duration_ms=1)
    seen = ask(mock['id'], 'GET', '/datasets/DST-0009')
    assert seen['source'] == 'observed' and json.loads(seen['body'])['dataset']['name'] == 'clientes'
    collection = project('exploration.collections.create', title='fijadas')['collection']
    project('exploration.collections.items.add', collection_id=collection['id'], title='uno', kind='HTTP',
            request={'kind': 'api', 'method': 'GET', 'url': '{{base}}/datasets/:dataset_id'},
            response={'body': '{"dataset": {"id": "FIJO"}}', 'headers': {'content-type': 'application/json'}},
            summary={'http_status': 200})
    pinned = ask(mock['id'], 'GET', '/datasets/DST-0001')
    assert pinned['source'] == 'pinned' and json.loads(pinned['body'])['dataset']['id'] == 'FIJO'
    project('exploration.mocks.update', mock_id=mock['id'], delay_ms=30, rules=[{'method': 'GET', 'path': '/datasets/{dataset_id}', 'repeat': 'cycle',
            'steps': [{'status': 503, 'delay_ms': 5}, {'status': 200, 'body': '{"ok": true}'}]}])
    with refused('VALIDATION_ERROR'):       # a scenario is for an operation the contract has
        project('exploration.mocks.update', mock_id=mock['id'], rules=[{'method': 'GET', 'path': '/otra', 'steps': [{'status': 200}]}])
    again = project('exploration.contract.save', **where, tests=[r['test'] for r in results])
    assert saved['saved'] == again['saved'] == len(project('materialization.implementations.list')['implementations'])
    assert '/broken' in project('exploration.contract.report', test_item_id=component['id'], results=[
        {k: r[k] for k in ('operation', 'classification', 'http_status', 'error')} for r in results])['markdown']


def test_a_newer_contract_replaces_the_operations(project, component):
    project('test_items.components.contract.attach', test_item_id=component['id'], raw=json.dumps(SPEC_V2))
    operations = project('test_items.components.get', test_item_id=component['id'])['item']['definition']['operations']
    assert len(operations) == 4 and any('tenant_id' in json.dumps(o) for o in operations)


# --------------------------------------------------------------------------- the Observador

def test_what_goes_through_a_tap_is_learnt_masked_and_its_changes_seen(project, refused):
    with refused('VALIDATION_ERROR'):
        project('exploration.taps.create', name='mal', listen_port=80, target='no-es-url')
    tap = project('exploration.taps.create', name='pedidos', listen_port=project('exploration.taps.list')['suggested_port'],
                  target='http://127.0.0.1:1')['tap']

    def seen(body, path='/api/items/7'):
        return project('exploration.taps.record', tap_id=tap['id'], method='GET', path=path, status=200,
                       response_text=json.dumps(body), duration_ms=1)['interface_id']
    one = seen({'id': 7, 'email': 'ana@acme.com', 'password': 'super-secreta'})
    assert seen({'id': 8, 'email': 'beto@acme.com', 'password': 'x'}, '/api/items/8') == one      # the same interface
    found = project('exploration.interfaces.get', interface_id=one)['interface']
    assert 'super-secreta' not in json.dumps(found)
    project('exploration.interfaces.set_baseline', interface_id=one)
    seen({'id': 'ocho'})
    after = project('exploration.interfaces.get', interface_id=one)['interface']
    assert after['drift'] and len(project('exploration.interfaces.list')['interfaces']) == 1


def test_the_recording_proxy_answers_as_its_target(project, sample_app):
    from feid_quality.platform.http.recording_proxy import RecordingProxy
    heard = []
    with socket.socket() as free:
        free.bind(('127.0.0.1', 0))
        port = free.getsockname()[1]
    proxy = RecordingProxy('x', port, sample_app.url, heard.append)
    try:
        answer = httpx.get(f'http://127.0.0.1:{port}/health', trust_env=False)
    finally:
        proxy.close()
    assert answer.status_code == 200 and answer.json() == {'status': 'ok'} and len(heard) == 1


def test_a_mock_answers_from_what_was_pinned_then_observed_then_the_contract(project, component, refused):
    from feid_quality.platform.http.mock_server import MockServer

    def ask(mock_id, method, path, **headers):
        return project('exploration.mocks.respond', mock_id=mock_id, method=method, path=path, headers=headers)
    with refused('VALIDATION_ERROR'):       # a component without a contract has nothing to answer with
        bare = project('test_items.components.register', name='Sin contrato')['item']
        project('exploration.mocks.create', name='vacío', listen_port=9391, test_item_id=bare['id'])
    mock = project('exploration.mocks.create', name='demo', listen_port=9391, test_item_id=component['id'])['mock']
    with refused('CONFLICT'):               # one port, one thing: the taps count too
        project('exploration.taps.create', name='t', listen_port=9391, target='http://127.0.0.1:1')
    first = ask(mock['id'], 'GET', '/datasets/DST-0001')
    assert first['source'] == 'contract' and first['status'] == 200 and 'dataset' in json.loads(first['body'])
    assert ask(mock['id'], 'GET', '/nada')['status'] == 404 and ask(mock['id'], 'GET', '/datasets/x', **{'x-mock-status': '500'})['status'] == 400
    tap = project('exploration.taps.create', name='observado', listen_port=9392, target='http://127.0.0.1:1',
                  test_item_id=component['id'])['tap']
    project('exploration.taps.record', tap_id=tap['id'], method='GET', path='/datasets/DST-0002', status=200,
            response_text=json.dumps({'dataset': {'id': 'DST-0002', 'name': 'clientes', 'rows': 5}}), duration_ms=1)
    seen = ask(mock['id'], 'GET', '/datasets/DST-0009')
    assert seen['source'] == 'observed' and json.loads(seen['body'])['dataset']['name'] == 'clientes'
    collection = project('exploration.collections.create', title='fijadas')['collection']
    project('exploration.collections.items.add', collection_id=collection['id'], title='uno', kind='HTTP',
            request={'kind': 'api', 'method': 'GET', 'url': '{{base}}/datasets/:dataset_id'},
            response={'body': '{"dataset": {"id": "FIJO"}}', 'headers': {'content-type': 'application/json'}},
            summary={'http_status': 200})
    pinned = ask(mock['id'], 'GET', '/datasets/DST-0001')
    assert pinned['source'] == 'pinned' and json.loads(pinned['body'])['dataset']['id'] == 'FIJO'
    project('exploration.mocks.update', mock_id=mock['id'], delay_ms=30, rules=[{'method': 'GET', 'path': '/datasets/{dataset_id}', 'repeat': 'cycle',
            'steps': [{'status': 503, 'delay_ms': 5}, {'status': 200, 'body': '{"ok": true}'}]}])
    with refused('VALIDATION_ERROR'):       # a scenario is for an operation the contract has
        project('exploration.mocks.update', mock_id=mock['id'], rules=[{'method': 'GET', 'path': '/otra', 'steps': [{'status': 200}]}])
    again = project('exploration.mocks.respond', mock_id=mock['id'], method='GET', path='/datasets/DST-0001', counts={'GET /datasets/{dataset_id}#0': 1})
    assert (again['status'], again['body'], again['delay_ms']) == (200, '{"ok": true}', 30)
    first = project('exploration.mocks.respond', mock_id=mock['id'], method='GET', path='/datasets/DST-0001', counts={})
    assert (first['status'], first['delay_ms'], first['source'], first['route']) == (503, 5, 'rule', 'GET /datasets/{dataset_id}#0')
    third = project('exploration.mocks.respond', mock_id=mock['id'], method='GET', path='/datasets/DST-0001', counts={'GET /datasets/{dataset_id}#0': 2})
    assert third['status'] == 503          # «cycle»: after the last step it starts over
    assert project('exploration.mocks.respond', mock_id=mock['id'], method='GET', path='/datasets/DST-0001', headers={'x-mock-delay': '99999'})['delay_ms'] == 10000
    project('exploration.mocks.update', mock_id=mock['id'], rules=[
        {'method': 'GET', 'path': '/datasets/{dataset_id}', 'when': [{'source': 'query', 'name': 'tenant', 'op': 'equals', 'value': 'acme'},
                                                                        {'source': 'header', 'name': 'X-Role', 'op': 'exists'}],
         'steps': [{'status': 403}]},
        {'method': 'GET', 'path': '/datasets/{dataset_id}', 'when': [{'source': 'body', 'name': '$.user.age', 'op': 'regex', 'value': '^1[0-7]$'}],
         'steps': [{'status': 422}]},
        {'method': 'GET', 'path': '/datasets/{dataset_id}', 'steps': [{'status': 200}]}])

    def when(path='/datasets/DST-0001', body='', **headers):
        return project('exploration.mocks.respond', mock_id=mock['id'], method='GET', path=path, headers=headers, body=body)
    assert when('/datasets/DST-0001?tenant=acme', **{'x-role': 'admin'})['status'] == 403
    assert when('/datasets/DST-0001?tenant=acme')['status'] == 200                 # every condition of a scenario must hold
    assert when(body='{"user": {"age": 15}}')['status'] == 422 and when(body='{"user": {"age": 30}}')['status'] == 200
    assert when(body='no es json')['status'] == 200
    with refused('VALIDATION_ERROR'):       # credentials never reach a mock
        project('exploration.mocks.update', mock_id=mock['id'], rules=[{'method': 'GET', 'path': '/ping', 'steps': [{'status': 200}],
                                                                          'when': [{'source': 'header', 'name': 'Authorization', 'op': 'exists'}]}])
    with refused('VALIDATION_ERROR'):       # a template that does not exist is not left as it is
        project('exploration.mocks.update', mock_id=mock['id'], rules=[{'method': 'GET', 'path': '/ping', 'steps': [{'status': 200, 'body': '{{nada.x}}'}]}])
    project('exploration.mocks.update', mock_id=mock['id'], rules=[{'method': 'GET', 'path': '/datasets/{dataset_id}', 'steps': [
        {'status': 200, 'body': '{"id": "{{path.dataset_id}}", "who": "{{query.who|anónimo}}", "h": "{{header.x-h}}", "age": {{body.u.age}}, "id2": "{{uuid}}"}'}]}])
    said = json.loads(when('/datasets/DST-0007?who=ana', body='{"u": {"age": 15}}', **{'x-h': 'a"b'})['body'])
    assert (said['id'], said['who'], said['h'], said['age']) == ('DST-0007', 'ana', 'a"b', 15) and len(said['id2']) == 36
    assert json.loads(when(body='{"u": {"age": 1}}')['body'])['who'] == 'anónimo'
    for broken in ('{{upper()}}', '{{nada(1)}}', '{{upper(query.x}}', '{{add(1)}}'):      # functions are read when saved, not when called
        with refused('VALIDATION_ERROR'):
            project('exploration.mocks.update', mock_id=mock['id'], rules=[{'method': 'GET', 'path': '/ping', 'steps': [{'status': 200, 'body': broken}]}])
    project('exploration.mocks.update', mock_id=mock['id'], rules=[{'method': 'GET', 'path': '/datasets/{dataset_id}', 'steps': [
        {'status': 200, 'body': '{"hi": "{{concat(\'Hola \', upper(default(query.who, \'anónimo\')))}}", "next": {{add(query.n, 1)}}, "end": "{{date(now(86400))}}"}'}]}])
    said = json.loads(when('/datasets/DST-0001?who=ana&n=4')['body'])
    assert (said['hi'], said['next']) == ('Hola ANA', 5) and len(said['end']) == 10
    nothing = json.loads(when()['body'])             # what the request lacks stays valid JSON
    assert (nothing['hi'], nothing['next']) == ('Hola ANÓNIMO', None)
    heard = []
    with socket.socket() as free:
        free.bind(('127.0.0.1', 0))
        port = free.getsockname()[1]
    server = MockServer('x', port, lambda m, p, q, h, b: (heard.append((m, p, q)) or (201, 'application/json', '{"ok": 1}', 'contract', 0)))
    try:
        answer = httpx.post(f'http://127.0.0.1:{port}/a?b=1', json={}, trust_env=False)
        preflight = httpx.options(f'http://127.0.0.1:{port}/a', trust_env=False)
    finally:
        server.close()
    assert answer.status_code == 201 and answer.headers['x-mock-source'] == 'contract' and heard == [('POST', '/a', 'b=1')]
    assert preflight.status_code == 204 and preflight.headers['access-control-allow-origin'] == '*'


# --------------------------------------------------------------------------- conversations

def test_a_turn_is_sent_and_its_answer_read(project, chat_app):
    env = project.environment(chat_app.url, 'bot')
    chat = {'message_path': '$.message', 'thread_request_path': '$.conversation_id', 'thread_response_path': '$.thread_id',
            'reply_path': '$.respuesta', 'options_path': ''}
    said = project('execution.conversations.turn', message='hola', request={
        'method': 'POST', 'environment_id': env, 'url': '/api/chat/messages', 'body': '{}', 'chat': chat})
    assert 'hola' in json.dumps(said['sent_body']) and (said['reply'] or said['problem'])


def test_a_conversation_keeps_its_thread_is_saved_and_runs_again_on_a_thread_of_its_own(project, chat_app):
    env = project.environment(chat_app.url, 'bot')
    chat = {'message_path': '$.message', 'thread_request_path': '$.conversation_id', 'thread_response_path': '$.thread_id',
            'reply_path': '$.respuesta', 'options_path': '$.conversation.replies[0].options[*].label'}
    request = {'method': 'POST', 'environment_id': env, 'url': '/api/chat/messages', 'chat': chat,
               'body': json.dumps({'message': '', 'attributes': {'consent': True}})}
    first = project('execution.conversations.turn', message='hola', request=request)
    assert first['reply'].startswith('¡Gracias por aceptar!') and first['thread_id'] and first['options'] == ['Sí', 'No']
    second = project('execution.conversations.turn', message='a mi familia', request=request, thread_id=first['thread_id'])
    assert second['thread_id'] == first['thread_id'] and 'nombre completo' in second['reply']
    assert chat_app.server.threads[first['thread_id']]['turn'] == 2                          # the same conversation there

    saved = project('execution.conversations.save_turn', request=request, message='hola', turn_number=1,
                    workflow_title='Cotizar')
    project('execution.conversations.save_turn', request=request, message='a mi familia', turn_number=2,
            workflow_id=saved['workflow_id'])
    assert project('execution.conversations.messages_of', workflow_id=saved['workflow_id'])['messages'] == ['hola', 'a mi familia']
    run, steps = project.run_target('WORKFLOW', saved['workflow_id'])
    assert run['outcome'] == 'PASSED' and len(steps) == 2, run
    assert len(chat_app.server.threads) == 2 and all(t['turn'] == 2 for t in chat_app.server.threads.values())


def test_the_map_of_a_conversation_keeps_its_branches(project, refused):
    test = project('materialization.implementations.create', title='bot', steps=[{
        'kind': 'CONVERSATION', 'technical': {'method': 'POST', 'path': '/'}}])['implementation']['id']
    turn = lambda m, o=None, offered=(): {'message': m, 'option': o, 'bot_reply': 'r', 'options_offered': list(offered)}   # noqa: E731
    record = lambda *path, **f: project('exploration.conversations.record_path', implementation_id=test, path=list(path), **f)   # noqa: E731
    record(turn('hola', offered=['Sí', 'No']), turn('Sí', 'Sí'), instructions='el objetivo')
    out = record(turn('hola', offered=['Sí', 'No']), turn('No', 'No', ['A']))
    assert [(n['depth'], n['message']) for n in out['tree']['nodes']] == [(0, 'hola'), (1, 'Sí'), (1, 'No')]
    assert [(b['messages'], b['option']) for b in out['pending']] == [(['hola', 'No'], 'A')]
    assert out['tree']['instructions'] == 'el objetivo'
    project('materialization.implementations.delete', implementation_id=test)
    with refused('NOT_FOUND'):
        project('exploration.conversations.for_implementation', implementation_id=test)


# --------------------------------------------------------------------------- trying without counting

def test_a_try_is_only_in_the_persons_history(project, sample_app):
    env = project.environment(sample_app.url)
    sent = project('execution.requests.send', request={'environment_id': env, 'url': '/health'})
    assert sent['counted'] is False and sent['result']['http_status'] == 200
    assert project('execution.history.list')['entries'] == []
    kept = project('exploration.records.add', request={'method': 'GET'}, summary={'key': 'k', 'name': 'salud'})['record']
    project('exploration.records.star', record_id=kept['id'], starred=True)
    project('exploration.records.clear')
    assert [r['id'] for r in project('exploration.records.list')['records']] == [kept['id']]


def test_a_collection_is_shared_exported_and_belongs_to_who_made_it(project, installation, refused):
    from feid_quality.modules.governance.api import Actor, ActorKind
    made = project('exploration.collections.create', title='API', shared=True)['collection']
    project('exploration.collections.items.add', collection_id=made['id'], kind='HTTP', title='salud',
            request={'method': 'GET', 'url': '/health'})
    beto = installation.as_(Actor('beto', ActorKind.HUMAN, 'Beto'))
    assert [c['title'] for c in beto('exploration.collections.list', project_id=project.id)['collections']] == ['API']
    with refused('PRECONDITION_FAILED'):
        beto('exploration.collections.delete', {'collection_id': made['id']}, project_id=project.id)
