"""What belongs to the installation: its people, models, connections, package between installations and starting from zero."""
import base64
import io
import json
import zipfile

import httpx
import pytest

from feid_quality.bootstrap.installation import Installation

PASSWORD = 'una-clave-larga'
FILE = lambda out: base64.b64decode(out['content_base64'])      # noqa: E731
OK = {'type': 'status', 'expected': 200}


def account(call, email='ana@acme.com'):
    return call('governance.accounts.register', first_name='Ana', last_name='Pérez', email=email, sign_in='PASSWORD',
                password=PASSWORD)['account']


# --------------------------------------------------------------------------- people

def test_an_account_is_told_apart_by_its_email_and_signs_in_with_its_password(call, installation, refused):
    made = account(call)
    with refused('CONFLICT'):
        account(call, 'ANA@acme.com')
    entered = call('governance.accounts.sign_in', sign_in='PASSWORD', email='Ana@ACME.com', password=PASSWORD)
    assert entered['account']['id'] == made['id']
    with refused('VALIDATION_ERROR'):
        call('governance.accounts.sign_in', sign_in='PASSWORD', email='ana@acme.com', password='no')
    with installation.runtime.engine.connect() as connection:
        assert PASSWORD not in repr(connection.exec_driver_sql('SELECT * FROM user_accounts').fetchall())
        assert PASSWORD not in repr(connection.exec_driver_sql('SELECT * FROM audit_events').fetchall())


def test_the_last_account_stays_and_only_a_person_makes_one(call, agent, refused):
    made = account(call)
    with refused('PRECONDITION_FAILED'):
        call('governance.accounts.delete', account_id=made['id'])
    with refused('FORBIDDEN'):
        agent('governance.accounts.register', {'first_name': 'x', 'last_name': 'y', 'email': 'x@y.co', 'password': PASSWORD})


# --------------------------------------------------------------------------- projects

def test_a_project_is_only_deleted_with_its_content_on_purpose(project, call, installation, refused, sample_app):
    env = project.environment(sample_app.url)
    project.run(project.http('x', 'GET', '/health', OK, environment=env))
    project('requirements.create', title='H')
    with refused('PRECONDITION_FAILED'):
        project('projects.delete')
    project('projects.delete', cascade=True)
    assert call('projects.list')['projects'] == []
    with installation.runtime.engine.connect() as connection:
        for table in ('requirements', 'test_implementations', 'test_executions', 'environments', 'test_runs'):
            assert connection.exec_driver_sql(f'SELECT count(*) FROM {table}').scalar() == 0, table


# --------------------------------------------------------------------------- the package between installations

@pytest.fixture
def furnished(project, sample_app):
    env = project.environment(sample_app.url, auth={'type': 'bearer', 'secret': 'CLAVE'})
    test = project.http('salud', 'GET', '/health', OK, environment=env)
    project.flow('flujo', {'alias': 'a', 'implementation_id': test}, environment=env)
    story = project('requirements.create', title='Historia', criteria=[{'text': 'uno'}])
    project('test_design.specifications.create', title='Caso', verifies={
        'requirement_id': story['id'], 'criterion_ids': [story['criteria'][0]['id']]})
    return project


def test_a_package_brings_everything_but_the_secrets_to_another_installation(furnished, call, tmp_path):
    call('governance.secrets.store', name='CLAVE', value='no-debe-viajar')
    package = call('portable.export', {}, furnished.id)['content_base64']
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(package))) as z:
        assert not any(b'no-debe-viajar' in z.read(n) for n in z.namelist())
    other = Installation(tmp_path / 'otra')
    try:
        other.local('portable.preview', {'content_base64': package, 'strategy': 'merge'})
        assert other.local('projects.list')['projects'] == []                # looking writes nothing
        other.local('portable.import', {'content_base64': package, 'strategy': 'merge'})
        [found] = other.local('projects.list')['projects']
        assert found['id'] == furnished.id
        titles = [i['title'] for i in other.local('materialization.implementations.list', project_id=furnished.id)['implementations']]
        assert titles == ['salud']
        assert other.local('test_design.specifications.list', project_id=furnished.id)['specifications'][0]['criterion_ids']
        again = other.local('portable.import', {'content_base64': package, 'strategy': 'merge'})
        assert not any(k['new'] for k in again['kinds'])
    finally:
        other.close()


@pytest.mark.parametrize('name', ['../fuera.json', 'C:/x.json', 'manifest.json/../../x'])
def test_a_package_never_writes_outside(call, refused, name):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, 'w') as z:
        z.writestr('manifest.json', '{}')
        z.writestr(name, '{}')
    with refused('VALIDATION_ERROR'):
        call('portable.import', content_base64=base64.b64encode(raw.getvalue()).decode(), strategy='merge')


def test_starting_from_zero_asks_for_the_word_and_leaves_nothing(furnished, call, refused):
    account(call)
    with refused('VALIDATION_ERROR'):
        call('workspace.reset', confirmation='sí')
    call('workspace.reset', confirmation='REINICIAR')
    assert call('projects.list')['projects'] == [] and call('governance.accounts.list')['accounts'] == []
    assert call('representation.schemas.list')['schemas']       # what every installation needs is there again


def test_the_diagnostics_carry_no_secret(furnished, call):
    call('governance.secrets.store', name='CLAVE', value='no-debe-salir')
    with zipfile.ZipFile(io.BytesIO(FILE(call('workspace.diagnostics')))) as z:
        assert z.namelist() and not any(b'no-debe-salir' in z.read(n) for n in z.namelist())


# --------------------------------------------------------------------------- AI models

def test_a_model_of_this_machine_answers_and_one_of_the_cloud_needs_permission(project, call, model, refused):
    assert call('governance.models.status')['ready']
    model.server.replies.append('hola')
    reply = project('test_design.drafts.reply', kind='requirement', current={}, history=[], text='¿qué tal?')
    assert reply['text'] == 'hola'
    cloud = call('governance.models.save', name='nube', provider='openai', endpoint='https://api.openai.com/v1', model='gpt')['model']
    call('governance.models.activate', model_id=cloud['id'])
    assert not call('governance.models.status')['ready']
    with refused('PRECONDITION_FAILED'):
        project('test_design.drafts.reply', kind='requirement', current={}, history=[], text='x')


def test_an_answer_that_is_not_what_was_asked_is_refused(project, model, refused):
    model.server.replies += ['esto no es JSON'] * 3
    with refused('PRECONDITION_FAILED'):
        project('requirements.drafts.generate', description='algo')


def test_what_is_talked_about_with_the_assistant_is_only_ones_own(project, installation):
    from feid_quality.modules.governance.api import Actor, ActorKind
    story = project('requirements.create', title='H')['id']
    subject = {'subject_type': 'REQUIREMENT', 'subject_id': story}
    ana, beto = (installation.as_(Actor(n, ActorKind.HUMAN, n)) for n in ('ana', 'beto'))
    thread = 'governance.assistant_threads.'
    ana(thread + 'append', {**subject, 'turns': [{'who': 'user', 'text': 'hola'}]}, project_id=project.id)
    assert beto(thread + 'get', subject, project_id=project.id)['exists'] is False
    ana(thread + 'remember', {**subject, 'remembers': False}, project_id=project.id)
    kept = ana(thread + 'append', {**subject, 'turns': [{'who': 'user', 'text': 'ya no'}]}, project_id=project.id)
    assert [t['text'] for t in kept['turns']] == ['hola']
    project('requirements.delete', requirement_id=story)
    assert ana(thread + 'list')['threads'] == []


# --------------------------------------------------------------------------- the team's configuration and the databases

def test_the_teams_configuration_travels_sealed_with_its_phrase(call, tmp_path, refused):
    call('governance.models.save', name='nube', provider='openai', endpoint='https://api.openai.com/v1', model='gpt', auth='bearer',
         allow_cloud=True, secret_value='clave-del-modelo')
    sealed = call('governance.team_config.export', phrase='una frase larga', models=True, storage=False)['content_base64']
    assert b'clave-del-modelo' not in base64.b64decode(sealed)
    other = Installation(tmp_path / 'otra')
    try:
        with refused('VALIDATION_ERROR'):
            other.local('governance.team_config.import', {'phrase': 'otra frase', 'content_base64': sealed})
        other.local('governance.team_config.import', {'phrase': 'una frase larga', 'content_base64': sealed})
        assert [m['name'] for m in other.local('governance.models.list')['models']] == ['nube']
    finally:
        other.close()


def test_azure_sql_is_not_started_without_its_connection(call, refused):
    assert call('governance.storage.get')['backend'] == 'sqlite'
    with refused('PRECONDITION_FAILED'):
        call('governance.storage.activate', backend='azure_sql')


# --------------------------------------------------------------------------- issue trackers

@pytest.fixture
def tracker(monkeypatch):
    """What was asked of Jira, answered here."""
    asked = []

    def handler(request):
        asked.append(request)
        if request.method == 'POST' and request.url.path.endswith('/issue'):
            return httpx.Response(201, json={'id': '1', 'key': 'P-7'})
        if '/transitions' in request.url.path:
            return httpx.Response(200, json={'transitions': []})
        return httpx.Response(200, json={'id': '1', 'key': 'P-7', 'displayName': 'QA', 'fields': {
            'summary': 's', 'status': {'name': 'Open', 'statusCategory': {'key': 'new'}}}})
    from feid_quality.platform.trackers import base
    monkeypatch.setattr(base, 'http_client', lambda **kw: httpx.Client(transport=httpx.MockTransport(handler)))
    return asked


def test_a_confirmed_defect_is_taken_to_the_tracker_once(project, call, tracker, refused):
    connector = call('governance.connectors.create', provider='jira', name='Jira', secret_ref='JIRA', secret_value='tok-de-jira',
                     allowed=True, settings={'site_url': 'https://acme.atlassian.net', 'email': 'qa@acme.com'})['connector']
    project('governance.connections.save', connector_id=connector['id'], target='P', work_item_type='Bug', receives_defects=True)
    defect = project('defects.report', title='Falla', description='Algo')['defect']
    sent = project('defects.dispatch', defect_id=defect['id'])
    assert sent['ok'] is False or project('defects.get', defect_id=defect['id'])['defect']['status'] == 'DISPATCHED'
    if not sent['ok']:          # it has to be confirmed first
        project('defects.confirm', defect_id=defect['id'])
        assert project('defects.dispatch', defect_id=defect['id'])['ok']
    assert project('defects.dispatches', defect_id=defect['id'])['dispatches'][0]['external_id'] == 'P-7'
    posted = [r for r in tracker if r.method == 'POST' and r.url.path.endswith('/issue')]
    assert len(posted) == 1 and posted[0].headers['authorization'].startswith('Basic ')
    assert 'tok-de-jira' not in json.dumps(call('governance.connectors.list'))


def test_a_defect_is_verified_by_running_its_test_again(project, sample_app):
    env = project.environment(sample_app.url)
    test = project.http('x', 'GET', '/health', OK, environment=env)
    defect = project('defects.report', title='Falla', detection={'kind': 'MANUAL', 'implementation_id': test})['defect']
    project('defects.confirm', defect_id=defect['id'])
    project('defects.resolve', defect_id=defect['id'])
    assert project('defects.verify', defect_id=defect['id'])['verified'] is True


def test_the_files_a_test_sends_travel_with_the_project_and_go_with_it(project, call, installation, sample_app):
    """WB-5b: a copy brings its own files (the test points to them, not to the original's); deleting the project
    deletes its files."""
    env = project.environment(sample_app.url)
    file = project('materialization.attachments.upload', filename='nota.txt', content_type='text/plain',
                   content_base64=base64.b64encode(b'viaja conmigo').decode())
    project.http('con archivo', 'POST', '/echo', OK, environment=env, body_mode='multipart', body=[{'name': 'f', **file}])
    package = call('portable.export', {}, project.id)['content_base64']
    call('portable.import', {'content_base64': package, 'strategy': 'copy'})
    copy = next(p['id'] for p in call('projects.list')['projects'] if p['id'] != project.id)
    [test] = call('materialization.implementations.list', {}, copy)['implementations']
    found = call('materialization.implementations.get', {'implementation_id': test['id']}, copy)['implementation']
    [part] = found['steps'][0]['technical']['body']
    assert part['attachment_id'] != file['attachment_id'] and part['filename'] == 'nota.txt'

    def files() -> int:
        with installation.runtime.engine.connect() as connection:
            return connection.exec_driver_sql('SELECT count(*) FROM attachments').scalar()
    assert files() == 2
    project('projects.delete', cascade=True)
    assert files() == 1
