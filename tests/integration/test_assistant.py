"""The AI assistant against a stand-in model —a spec written from a description, a form refined, a conversation judged
and its next turn suggested— and that what goes to a report never carries the value of a secret."""
import base64
import json

import pytest

from feid_quality.entrypoints.agents import protocol

FILE = lambda out: base64.b64decode(out['content_base64'])      # noqa: E731
TALK = [{'who': 'user', 'text': 'quiero un pedido'}, {'who': 'bot', 'text': '¿De qué producto?', 'options': ['Café', 'Té']}]


# --------------------------------------------------------------------------- the assistant

def test_a_spec_is_written_from_a_description_validated_and_not_saved(project, model):
    made = project('agents.specs.generate', description='Que /health conteste 200')
    assert made['spec']['format'] == 'ltw.spec/1' and made['spec']['cases'][0]['path'] == '/health'
    assert 'Que /health conteste 200' in model.requests[-1]['body']['messages'][-1]['content']
    assert project('materialization.implementations.list')['implementations'] == []


def test_a_test_case_of_the_form_is_refined_and_what_does_not_fit_is_refused(project, model, refused):
    item = {'title': 'Cobro', 'preconditions': '', 'steps': [{'action': 'pagar', 'expected': 'recibo'}]}
    draft = project('test_design.drafts.refine', kind='test_case', item=item, instruction='hazlo más claro')['draft']
    assert draft['title'] == 'Cobro (refinada)' and draft['steps'][0]['action'] == 'pagar'
    model.server.replies += ['no es JSON'] * 3
    with refused('PRECONDITION_FAILED'):
        project('test_design.drafts.refine', kind='test_case', item=item, instruction='otra vez')


def test_a_conversation_is_judged_and_its_next_turn_suggested(project, model, refused):
    model.server.replies.append('Veredicto: {"pass": true, "reasoning": "El bot pide el producto con opciones."}')
    verdict = project('execution.conversations.judge', messages=TALK, criterion='Pide el producto')
    assert verdict['passed'] and verdict['reasoning']
    assert 'Pide el producto' in model.requests[-1]['body']['messages'][-1]['content']
    model.server.replies += ['{"pass": "quizá"}'] * 3                        # never an invented verdict
    with refused('PRECONDITION_FAILED'):
        project('execution.conversations.judge', messages=TALK)
    model.server.replies.clear()
    model.server.replies.append(json.dumps({'text': 'Café', 'option': 'Café', 'done': False, 'collected': {'producto': 'Café'}}))
    turn = project('execution.conversations.suggest_turn', messages=TALK, instruction='Pide un café', data_goals=['producto'])
    assert turn == {'text': 'Café', 'option': 'Café', 'done': False, 'collected': {'producto': 'Café'}}
    model.server.replies.append(json.dumps({'reply': 'Elige una de las opciones del bot.', 'action': 'continue',
                                            'autopilot': True, 'instruction': 'Pide un café'}))
    help_ = project('execution.conversations.assistant_reply', conversation=TALK, text='¿qué hago ahora?')
    assert help_['reply'] == 'Elige una de las opciones del bot.' and help_['action'] == 'continue' and help_['autopilot']


def test_without_a_model_the_assistant_says_why_and_nothing_is_sent(project, refused):
    with refused('PRECONDITION_FAILED'):
        project('execution.conversations.judge', messages=TALK)


# --------------------------------------------------------------------------- secrets in what is reported

def test_a_failure_report_shows_the_request_without_the_secret(agent, call, sample_app):
    call('governance.secrets.store', name='CLAVE_API', value='tok-secreto-123')
    spec = {'format': 'ltw.spec/1', 'name': 'Secreto', 'project': 'Agente',
            'environments': [{'name': 'api', 'base_url': sample_app.url}],
            'cases': [{'name': 'items', 'method': 'GET', 'path': '/api/items',
                       'headers': {'Authorization': 'Bearer {{secret:CLAVE_API}}', 'X-Clave': '{{secret:CLAVE_API}}'},
                       'assertions': [{'type': 'status', 'expected': 418}]}]}
    report = protocol.run(agent, spec)
    [failure] = report['failures']
    assert failure['request']['headers'] and 'tok-secreto-123' not in json.dumps(report)
    assert 'tok-secreto-123' not in failure['brief_markdown'] and 'tok-secreto-123' not in failure['repro']['curl']


def test_the_evidence_of_a_run_never_carries_the_secret(project, call, sample_app):
    call('governance.secrets.store', name='CLAVE', value='tok-secreto-456')
    env = project.environment(sample_app.url, auth={'type': 'bearer', 'secret': 'CLAVE'})
    test = project.http('items', 'GET', '/api/items', {'type': 'status', 'expected': 418}, environment=env,
                        headers={'X-Otra': '{{secret:CLAVE}}'})
    record = project.run(test)
    assert record['status'] == 'failed'
    for format in ('md', 'html'):
        text = FILE(project('execution.evidence_report.export', record_id=record['id'], format=format)).decode('utf-8')
        assert 'items' in text and 'tok-secreto-456' not in text, format


# --------------------------------------------------------------------------- explaining a failure

def _unsaved_failure(project, sample_app, **request):
    """A try in the bench that came back 401 (the service asks for a token), with nothing saved behind it."""
    env = project.environment(sample_app.url)
    sent = project('execution.requests.send', request={'environment_id': env, 'url': '/api/items', **request})
    assert sent['result']['http_status'] == 401
    return sent['execution']


def test_a_failure_is_explained_after_showing_what_would_leave_the_machine(project, sample_app, model, call):
    call('governance.secrets.store', name='CLAVE_EXPLICAR', value='tok-explicar-987')
    unsaved = _unsaved_failure(project, sample_app, headers={'X-Clave': '{{secret:CLAVE_EXPLICAR}}'})
    preview = project('execution.failure.explain', unsaved=unsaved, send=False)
    assert preview['answer'] is None and model.requests == []              # looking is not sending
    assert '/api/items' in preview['user'] and '401' in preview['user']
    assert 'tok-explicar-987' not in preview['user']
    asked = project('execution.failure.explain', unsaved=unsaved, send=True)
    assert asked['answer'].startswith('**Qué pasó**')
    sent = model.requests[-1]['body']['messages'][-1]['content']
    assert sent == preview['user'] and 'tok-explicar-987' not in json.dumps(model.requests)


def test_a_failure_cannot_be_explained_without_a_model_or_with_one_that_may_not_receive_data(
        project, sample_app, call, refused):
    unsaved = _unsaved_failure(project, sample_app)
    with refused('PRECONDITION_FAILED'):                                         # none in use
        project('execution.failure.explain', unsaved=unsaved, send=True)
    saved = call('governance.models.save', name='nube', provider='openai', endpoint='https://modelo.example.com/v1',
                 model='x', secret_ref='')
    call('governance.models.activate', model_id=saved['model']['id'])
    assert project('execution.failure.explain', unsaved=unsaved, send=False)['user']      # the preview needs no model
    with refused('PRECONDITION_FAILED'):                                         # cloud, not allowed to leave
        project('execution.failure.explain', unsaved=unsaved, send=True)


def test_what_the_team_wrote_about_a_test_goes_after_the_failure_when_it_is_explained(project, sample_app, model):
    env = project.environment(sample_app.url)
    test = project.http('Ver items', 'GET', '/api/items', {'type': 'status', 'expected': 200}, environment=env)
    project('materialization.implementations.update', implementation_id=test,
            attributes={'docs': 'Debe devolver la lista **solo** con sesión. Dueño: equipo-pedidos.'})
    record = project.run(test)
    assert record['status'] == 'failed'
    preview = project('execution.failure.explain', record_id=record['id'], send=False)['user']
    assert 'equipo-pedidos' in preview and 'Documentación del equipo' in preview
    assert preview.index('/api/items') < preview.index('Documentación del equipo')       # the failure comes first
    project('execution.failure.explain', record_id=record['id'], send=True)
    assert 'equipo-pedidos' in model.requests[-1]['body']['messages'][-1]['content']
    edited = project('execution.failure.explain', record_id=record['id'], send=False,
                     documentation='Lo que escribí ahora, sin guardar.')['user']
    assert 'Lo que escribí ahora' in edited and 'equipo-pedidos' not in edited         # what the person sees wins


def test_a_try_from_a_collection_brings_the_documentation_of_its_collection_and_folders(project, sample_app):
    env = project.environment(sample_app.url)
    made = project('exploration.collections.create', title='API de pedidos', description='Servicio de **pedidos**.')[
        'collection']
    other = project('exploration.collections.create', title='Otra', description='Nada que ver con esto.')['collection']
    for path, docs in (('Items', 'Los items requieren token.'), ('Items / Lectura', 'Solo lecturas.')):
        project('exploration.collections.folders.create', collection_id=made['id'], path=path)
        project('exploration.collections.folders.document', collection_id=made['id'], path=path, docs=docs)
    item = project('exploration.collections.items.add', collection_id=made['id'], kind='HTTP', title='Listar',
                   request={'method': 'GET'}, folder='Items / Lectura', note='Lista todo.')['item']
    sent = project('execution.requests.send', request={'environment_id': env, 'url': '/api/items'})['execution']
    preview = project('execution.failure.explain', unsaved=sent, send=False, collection_item_id=item['id'],
                      documentation='Lista todo.')['user']
    order = [preview.index(x) for x in ('API de pedidos', 'Carpeta «Items»', 'Carpeta «Items / Lectura»', 'Lista todo.')]
    assert order == sorted(order) and 'Nada que ver' not in preview                    # outermost first, only its own
    assert 'Los items requieren token' in preview and 'Solo lecturas' in preview
    assert 'Documentación del equipo' not in project('execution.failure.explain', unsaved=sent, send=False)['user']


def test_a_follow_up_question_goes_with_the_report_and_what_was_said_and_the_question_is_never_cut(
        project, sample_app, model, call):
    call('governance.secrets.store', name='CLAVE_SEGUIR', value='tok-seguir-555')
    unsaved = _unsaved_failure(project, sample_app, headers={'X-Clave': '{{secret:CLAVE_SEGUIR}}'})
    talk = [{'who': 'assistant', 'text': 'Falta el token.'}, {'who': 'user', 'text': 'Tengo tok-seguir-555 en el header'}]
    preview = project('execution.failure.follow_up', unsaved=unsaved, turns=talk, question='¿Y si es el ambiente?',
                      send=False)
    assert preview['answer'] is None and model.requests == []
    user = preview['user']
    assert '/api/items' in user and 'Falta el token.' in user and user.rstrip().endswith('¿Y si es el ambiente?')
    assert 'tok-seguir-555' not in user and 'continuación' in preview['system']       # secrets out, even from the talk
    asked = project('execution.failure.follow_up', unsaved=unsaved, turns=talk, question='¿Y si es el ambiente?',
                    send=True)
    assert asked['answer'] and model.requests[-1]['body']['messages'][-1]['content'] == user
    long = 'p' * 20000                                                                # a huge question: the report gives way
    cut = project('execution.failure.follow_up', unsaved=unsaved, question=long, send=False)['user']
    assert cut.endswith('p' * 3000) and '/api/items' in cut and len(cut) < 14100


# --------------------------------------------------------------------------- proposing checks for a request (AI-5)

ANSWER = {'http_status': 200, 'duration_ms': 42, 'headers': {'content-type': 'application/json', 'set-cookie': 'sid=zzz'},
          'body': json.dumps({'id': 7, 'name': 'café', 'created_at': '2026-01-01T00:00:00Z'})}


def test_proposed_checks_are_shown_first_and_never_carry_a_secret(project, model, call):
    call('governance.secrets.store', name='CLAVE', value='tok-secreto-789')
    answer = {**ANSWER, 'body': json.dumps({'id': 7, 'token': 'tok-secreto-789'})}
    before = len(model.requests)
    seen = project('materialization.assertions.propose', method='GET', path='/api/items/7', answer=answer,
                   volatile=['$.created_at'], documentation='El id es numérico')
    assert seen['proposals'] is None and len(model.requests) == before            # nothing was asked
    assert 'GET /api/items/7' in seen['user'] and '$.created_at' in seen['user'] and 'El id es numérico' in seen['user']
    assert 'tok-secreto-789' not in seen['user'] and 'sid=zzz' not in seen['user']   # secret value and Set-Cookie stay


def test_each_proposed_check_is_validated_tried_on_the_answer_and_only_offered(project, model, refused):
    rules = [{'type': 'json_equals', 'path': '$.name', 'expected': 'té', 'reason': 'el nombre'},      # does not hold
             {'type': 'status', 'expected': 200, 'reason': 'el servicio responde'},
             {'type': 'json_type', 'path': '$.id', 'expected': 'integer', 'reason': 'el id es numérico'},
             {'type': 'json_exists', 'path': '$.name', 'reason': 'ya la tiene'},                       # already on the request
             {'type': 'inventada', 'reason': 'no existe'},
             {'type': 'json_exists', 'path': 'id', 'reason': 'ruta sin $'}]
    model.server.replies.append('```json\n' + json.dumps({'rules': rules}) + '\n```')
    found = project('materialization.assertions.propose', method='GET', path='/api/items/7', answer=ANSWER, send=True,
                    existing=[{'type': 'json_exists', 'path': '$.name'}])
    assert [p['rule']['type'] for p in found['proposals']] == ['status', 'json_type', 'json_equals']   # holding ones first
    assert [p['holds'] for p in found['proposals']] == [True, True, False]
    assert found['proposals'][0]['reason'] == 'el servicio responde' and found['proposals'][2]['actual']
    assert 'reason' not in found['proposals'][0]['rule'] and len(found['dropped']) == 2
    model.server.replies += ['no es JSON'] * 2
    with refused('PRECONDITION_FAILED'):
        project('materialization.assertions.propose', method='GET', path='/x', answer=ANSWER, send=True)


# --------------------------------------------------------------------------- proposing cases for an operation (AI-6)

CONTRACT = {'openapi': '3.0.0', 'info': {'title': 'Pedidos', 'version': '1'}, 'paths': {'/orders': {'post': {
    'summary': 'Crear un pedido',
    'requestBody': {'content': {'application/json': {'schema': {'type': 'object', 'required': ['qty'], 'properties': {
        'qty': {'type': 'integer', 'minimum': 1, 'maximum': 99}}}}}},
    'responses': {'201': {'description': 'creado'}, '400': {'description': 'cantidad inválida'}}}}}}


@pytest.fixture
def orders(project):
    item = project('test_items.components.register', name='Pedidos')['item']
    project('test_items.components.contract.attach', test_item_id=item['id'], raw=json.dumps(CONTRACT))
    return item['id']


def test_proposed_cases_show_the_operation_and_never_carry_a_secret(project, model, call, orders, refused):
    call('governance.secrets.store', name='CLAVE', value='tok-secreto-789')
    before = len(model.requests)
    seen = project('materialization.cases.propose', component_id=orders, method='POST', path='/orders',
                   body='{"qty": 2, "token": "tok-secreto-789"}', documentation='La cantidad es por línea')
    assert seen['cases'] is None and len(model.requests) == before and seen['operation'] == 'POST /orders'
    assert '"maximum": 99' in seen['user'] and '400' in seen['user'] and 'La cantidad es por línea' in seen['user']
    assert 'tok-secreto-789' not in seen['user']
    with refused('PRECONDITION_FAILED'):                      # the contract does not declare it
        project('materialization.cases.propose', component_id=orders, method='GET', path='/orders')


def test_each_proposed_case_is_validated_completed_from_the_base_and_only_offered(project, model, orders, refused):
    cases = [{'name': 'Cantidad cero', 'reason': 'por debajo del mínimo', 'expected_status': 400, 'body': {'qty': 0},
              'assertions': [{'type': 'json_exists', 'path': '$.error'}]},
             {'name': 'Sin cuerpo', 'reason': 'falta lo requerido', 'expected_status': 422, 'body': None},
             {'name': 'Igual que la base', 'expected_status': 201},
             {'name': 'Estado raro', 'expected_status': 'x'},
             {'name': 'Regla inventada', 'expected_status': 400, 'body': {'qty': 100},
              'assertions': [{'type': 'inventada'}]},
             {'name': 'Query rara', 'expected_status': 400, 'query': {'a': {'b': 1}}}]
    model.server.replies.append('```json\n' + json.dumps({'cases': cases}) + '\n```')
    found = project('materialization.cases.propose', component_id=orders, method='POST', path='/orders',
                    body='{"qty": 2}', query={'dry': 'true'}, send=True)
    assert [c['name'] for c in found['cases']] == ['Cantidad cero', 'Sin cuerpo'] and len(found['dropped']) == 3
    zero, bare = found['cases']
    assert json.loads(zero['body']) == {'qty': 0} and zero['query'] == {'dry': 'true'}      # the base fills what it leaves out
    assert zero['assertions'][0] == {'type': 'status', 'expected': 400} and len(zero['assertions']) == 2
    assert zero['declared'] is True and bare['declared'] is False and bare['body'] == ''
    model.server.replies += ['no es JSON'] * 2
    with refused('PRECONDITION_FAILED'):
        project('materialization.cases.propose', component_id=orders, method='POST', path='/orders', send=True)


# --------------------------------------------------------------------------- the model working on the bench (AI-7)

OPEN = {'name': 'crear pedido', 'method': 'POST', 'url': '/orders', 'query': {}, 'body': '{"qty": 2}', 'path_params': {},
        'headers': {'Authorization': 'Bearer tok-secreto-789', 'X-Tenant': 'acme'}, 'assertions': []}


def test_the_bench_assistant_shows_what_it_would_send_without_secrets_and_asks_nothing(project, model, call):
    call('governance.secrets.store', name='CLAVE', value='tok-secreto-789')
    before = len(model.requests)
    seen = project('materialization.bench_agent.step', request=OPEN, documentation='La cantidad es por línea',
                   answer={'http_status': 201, 'duration_ms': 9, 'headers': {'Set-Cookie': 'sid=zzz'}, 'body': '{"id": 1}'},
                   turns=[{'who': 'user', 'text': 'hola'}], message='agrega reglas')
    assert seen['say'] is None and len(model.requests) == before
    assert 'POST /orders' in seen['user'] and 'La cantidad es por línea' in seen['user'] and 'agrega reglas' in seen['user']
    assert 'tok-secreto-789' not in seen['user'] and 'sid=zzz' not in seen['user'] and 'acme' in seen['user']


def test_the_bench_assistant_reads_between_answers_and_only_proposes_what_a_tool_allows(project, model, orders, refused):
    first = {'say': 'Busco la operación.', 'calls': [{'tool': 'find_operations', 'text': 'orders'},
                                                      {'tool': 'read_operation', 'method': 'POST', 'path': '/orders'}]}
    second = {'say': 'Propongo esto.', 'calls': [
        {'tool': 'set_request', 'method': 'put', 'body': {'qty': 5}, 'query': {'dry': None}},
        {'tool': 'set_request', 'headers': {'Authorization': 'Bearer otro'}},             # a credential: not allowed
        {'tool': 'add_assertions', 'rules': [{'type': 'status', 'expected': 201}, {'type': 'inventada'}]},
        {'tool': 'send'}, {'tool': 'guardar'}]}                                            # saving is not a tool
    model.server.replies += [json.dumps(first), json.dumps(second)]
    before = len(model.requests)
    found = project('materialization.bench_agent.step', component_id=orders, request=OPEN, message='ajusta', send=True)
    assert len(model.requests) == before + 2 and len(found['looked_at']) == 2           # it read, then answered
    assert '"maximum": 99' in model.requests[-1]['body']['messages'][-1]['content']      # what the contract says reached it
    assert [c['tool'] for c in found['changes']] == ['set_request', 'add_assertions', 'send']
    edit, rules, _ = found['changes']
    assert edit['change']['method'] == 'PUT' and json.loads(edit['change']['body']) == {'qty': 5}
    assert rules['change']['rules'] == [{'type': 'status', 'expected': 201}] and len(found['dropped']) == 3
    model.server.replies += ['dime más, sin JSON'] * 2                                    # a model that only talks
    talk = project('materialization.bench_agent.step', request=OPEN, message='hola', send=True)
    assert talk['say'] == 'dime más, sin JSON' and talk['changes'] == []


def test_the_bench_assistant_only_proposes_importing_a_contract_into_a_component_that_exists(project, model, orders):
    project('test_items.components.register', name='Sin contrato')
    first = {'say': 'Miro los componentes.', 'calls': [{'tool': 'list_components'}]}
    second = {'say': 'Lo importo.', 'calls': [
        {'tool': 'import_contract', 'url': 'https://api.example.com/openapi.json', 'component': 'pedidos', 'tags': ['orders']},
        {'tool': 'import_contract', 'url': 'https://api.example.com/openapi.json', 'component': 'Fantasma'},
        {'tool': 'import_contract', 'url': 'ftp://api.example.com/openapi.json', 'component': 'Pedidos'},
        {'tool': 'import_contract', 'url': 'https://api.example.com/openapi.json'}]}
    model.server.replies += [json.dumps(first), json.dumps(second)]
    found = project('materialization.bench_agent.step', request=OPEN, message='importa el contrato', send=True)
    assert found['looked_at'] == ['listó los componentes del proyecto']
    listing = model.requests[-1]['body']['messages'][-1]['content']
    assert '- Pedidos — 1 operación(es)' in listing and '- Sin contrato — sin contrato' in listing   # what the model saw
    (proposal,) = found['changes']                          # the other three: unknown component, not http(s), no component
    assert proposal['tool'] == 'import_contract' and len(found['dropped']) == 3
    assert proposal['change'] == {'tool': 'import_contract', 'url': 'https://api.example.com/openapi.json',
                                  'component': 'Pedidos', 'component_id': orders, 'tags': ['orders']}
    assert 'Pedidos' in proposal['description'] and 'orders' in proposal['description']
    assert any('Fantasma' in why and 'Pedidos' in why for why in found['dropped'])      # it says which components exist
    # asking changes nothing: the component keeps the contract it had
    assert len(project('test_items.components.get', test_item_id=orders)['item']['definition']['operations']) == 1


def test_the_bench_assistant_only_proposes_keeping_the_request_in_a_collection_and_never_creates_one(project, model):
    mine = project('exploration.collections.create', title='Mis pedidos')['collection']
    project('exploration.collections.create', title='Del equipo', shared=True)
    first = {'say': 'Miro las colecciones.', 'calls': [{'tool': 'list_collections'}]}
    second = {'say': 'La guardo.', 'calls': [
        {'tool': 'save_to_collection', 'collection': 'mis PEDIDOS', 'name': 'Crear pedido', 'note': 'ok'},
        {'tool': 'save_to_collection', 'collection': 'Archivo nuevo'},
        {'tool': 'save_to_collection', 'collection': '   '},
        {'tool': 'save_to_collection', 'collection': 'X', 'name': {'a': 1}}]}
    model.server.replies += [json.dumps(first), json.dumps(second)]
    found = project('materialization.bench_agent.step', request=OPEN, message='guarda esto', send=True)
    assert found['looked_at'] == ['listó las colecciones']
    listing = model.requests[-1]['body']['messages'][-1]['content']
    assert '- Mis pedidos — personal, 0 elemento(s)' in listing and '- Del equipo — compartida, 0 elemento(s)' in listing
    existing, new = found['changes']                        # the other two: no name, a name that is not text
    assert len(found['dropped']) == 2
    assert existing['change'] == {'tool': 'save_to_collection', 'collection': 'Mis pedidos', 'collection_id': mine['id'],
                                  'name': 'Crear pedido', 'note': 'ok'}
    assert new['change']['collection_id'] is None and 'nueva, personal' in new['description']
    assert 'Mis pedidos' in existing['description'] and 'nueva' not in existing['description']
    titles = [c['title'] for c in project('exploration.collections.list')['collections']]
    assert sorted(titles) == ['Del equipo', 'Mis pedidos']       # asking created nothing: no «Archivo nuevo»


# --------------------------------------------------------------------------- what is said about a saved test is kept (AI-8)

def test_what_is_said_about_a_saved_test_is_kept_noted_forgotten_and_goes_with_the_test(project, sample_app, installation):
    from feid_quality.modules.governance.api import Actor, ActorKind
    test = project.http('Ver items', 'GET', '/api/items', {'type': 'status', 'expected': 200})
    subject = {'subject_type': 'TEST_IMPLEMENTATION', 'subject_id': test}
    ana, beto = (installation.as_(Actor(n, ActorKind.HUMAN, n)) for n in ('ana', 'beto'))
    thread = 'governance.assistant_threads.'
    ana(thread + 'append', {**subject, 'turns': [{'who': 'user', 'text': 'Explica el fallo'},
                                                  {'who': 'assistant', 'text': 'Falta la sesión'},
                                                  {'who': 'note', 'text': 'Envié la petición. Respuesta 401'}]},
        project_id=project.id)
    assert [t['who'] for t in ana(thread + 'get', subject, project_id=project.id)['turns']] == ['user', 'assistant', 'note']
    assert beto(thread + 'get', subject, project_id=project.id)['exists'] is False                # only the one who said it
    assert ana(thread + 'list')['threads'][0]['kind'] == 'Prueba o conversación'
    ana(thread + 'trim', {**subject, 'keep_last': 0}, project_id=project.id)                      # «Olvidar lo hablado»
    assert ana(thread + 'get', subject, project_id=project.id)['turns'] == []
    ana(thread + 'append', {**subject, 'turns': [{'who': 'user', 'text': 'otra vez'}]}, project_id=project.id)
    project('materialization.implementations.delete', implementation_id=test)
    assert ana(thread + 'list')['threads'] == []
