"""The AI assistant against a stand-in model —a spec written from a description, a form refined, a conversation judged
and its next turn suggested— and that what goes to a report never carries the value of a secret."""
import base64
import json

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
