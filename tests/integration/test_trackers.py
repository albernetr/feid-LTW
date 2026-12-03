"""The issue trackers, Azure DevOps and Jira, against a stand-in of each: connecting, a defect delivered with its
evidence, what changed there read back, the verification written back and a ticket changed by hand."""
import pytest

from sample_app.fake_trackers import FakeTrackers

PAT = 'pat-de-prueba'
SETTINGS = {'azure_devops': {'organization': 'feid-lwt'}, 'jira': {'site_url': 'http://no-se-usa', 'email': 'qa@ejemplo.com'}}
TARGET = {'azure_devops': 'fwt', 'jira': 'LTW'}
BRIEF = {'format': 'ltw.failure/1', 'title': 'GET /health respondió 500', 'kind': 'assertion'}


@pytest.fixture
def fake():
    with FakeTrackers(token=PAT) as server:
        yield server


def connect(call, project, fake, provider, secret=PAT):
    connector = call('governance.connectors.create', provider=provider, name=f'Gestor {provider}', secret_ref=f'LTW_{provider}',
                     secret_value=secret, settings=SETTINGS[provider], endpoint=fake.url, allow_evidence=True)['connector']
    connection = project('governance.connections.save', connector_id=connector['id'], target=TARGET[provider],
                         receives_defects=True)['connection']
    return connector, connection


@pytest.mark.parametrize('provider', ['azure_devops', 'jira'])
def test_a_defect_goes_to_the_tracker_and_comes_back_fixed_and_verified(call, project, fake, provider):
    connector, connection = connect(call, project, fake, provider)
    assert call('governance.connectors.test', connector_id=connector['id'])['ok']
    assert project('governance.connections.test', connection_id=connection['id'])['ok']
    assert PAT not in str(call('governance.connectors.list'))                       # its name, never its value

    defect = project('defects.report', title='El health falla', severity='HIGH', failure_brief=BRIEF)['defect']
    sent = project('defects.dispatch', defect_id=defect['id'])
    assert sent['ok'], sent['message']
    external = sent['dispatch']['external_id']
    if provider == 'azure_devops':
        item = fake.work_items[int(external)]
        assert item['fields']['System.Title'].endswith('El health falla')
        assert item['fields']['System.Tags'] == 'LTW' and item['fields']['Microsoft.VSTS.Common.Severity'] == '2 - High'
        assert item['relations'], 'the evidence is attached to the work item'
        fake.work_items[int(external)]['fields']['System.State'] = 'Resolved'           # fixed there
    else:
        issue = fake.issues[external]
        assert issue['fields']['summary'].endswith('El health falla') and issue['fields']['labels'] == ['LTW']
        issue['status'] = '31'
    assert any(a['name'].endswith('.ltw.json') or a['name'] == external for a in fake.attachments)

    synced = project('defects.sync', defect_id=defect['id'])
    assert synced['ok'] and synced['changed'] and synced['defect']['status'] == 'RESOLVED', synced

    closed = project('defects.notify_tracker', defect_id=defect['id'], action='close')
    assert closed['ok'], closed['message']
    if provider == 'azure_devops':
        assert fake.work_items[int(external)]['fields']['System.State'] == 'Closed'
        assert 'pasó' in fake.work_items[int(external)]['comments'][-1]
    else:
        assert fake.issues[external]['status'] == '31' and fake.issues[external]['comments']


@pytest.mark.parametrize('provider, person, shown', [('azure_devops', 'ana@ejemplo.com', 'ana@ejemplo.com'),
                                                     ('jira', 'Ana QA', 'Ana QA')])
def test_a_ticket_is_read_assigned_and_moved_by_hand(call, project, fake, provider, person, shown, refused):
    _, connection = connect(call, project, fake, provider)
    defect = project('defects.report', title='A mano')['defect']
    ticket = project('defects.dispatch', defect_id=defect['id'])['dispatch']['external_id']
    read = project('governance.tickets.get', connection_id=connection['id'], ticket=ticket)
    assert read['title'].endswith('A mano') and read['states']
    changed = project('governance.tickets.update', connection_id=connection['id'], ticket=ticket, assign_to=person,
                      state='en curso' if provider == 'jira' else 'active')
    assert changed == {'assigned_to': shown, 'state': 'En curso' if provider == 'jira' else 'Active'}
    with refused('PRECONDITION_FAILED', 'no'):                                       # a state it does not have
        project('governance.tickets.update', connection_id=connection['id'], ticket=ticket, state='Inventado')


def test_a_wrong_secret_is_told_as_such_and_the_defect_is_not_lost(call, project, fake):
    connector, _ = connect(call, project, fake, 'azure_devops', secret='otro-pat')
    tested = call('governance.connectors.test', connector_id=connector['id'])
    assert not tested['ok'] and 'credenciales' in tested['message']
    defect = project('defects.report', title='No llega')['defect']
    sent = project('defects.dispatch', defect_id=defect['id'])
    assert not sent['ok'] and sent['dispatch']['status'] == 'FAILED'
    assert project('defects.get', defect_id=defect['id'])['defect']['status'] == 'DETECTED'


def test_a_work_item_number_is_checked_before_anything_is_sent(call, project, fake, refused):
    _, connection = connect(call, project, fake, 'azure_devops')
    before = len(fake.calls)
    with refused('PRECONDITION_FAILED', 'número del work item'):
        project('governance.tickets.get', connection_id=connection['id'], ticket='../../_apis/projects')
    assert len(fake.calls) == before
