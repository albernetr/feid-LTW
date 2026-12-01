"""The documents: specification, evidence, health and status reports, in every format and with the team's templates."""
import base64
import io
import zipfile

import pytest

OK = {'type': 'status', 'expected': 200}
FILE = lambda out: base64.b64decode(out['content_base64'])      # noqa: E731


@pytest.fixture
def furnished(project, sample_app):
    env = project.environment(sample_app.url)
    good = project.http('salud', 'GET', '/health', OK, environment=env)
    bad = project.http('mal <b>', 'GET', '/no', OK, environment=env)
    flow = project.flow('flujo', {'alias': 'a', 'implementation_id': good}, {'alias': 'b', 'implementation_id': bad}, environment=env)
    story = project('requirements.create', title='Historia <script>', criteria=[{'text': 'uno'}, {'text': 'dos'}])
    spec = project('test_design.specifications.create', title='Caso', steps=[{'action': 'abrir', 'expected': 'se ve'}], verifies={
        'requirement_id': story['id'], 'criterion_ids': [story['criteria'][0]['id']]})
    suite = project('test_design.suites.create', title='Suite', environment_id=env,
                    members=[{'member_type': 'WORKFLOW', 'member_id': flow}])['suite']['id']
    run, _ = project.run_target('SUITE', suite)
    record = project.run(bad)
    return {'story': story['id'], 'case': spec['id'], 'suite': suite, 'test': bad, 'run': run['id'], 'record': record['id']}


@pytest.mark.parametrize('kind', ['story', 'matrix', 'test_case', 'suite', 'case', 'evidence'])
def test_every_report_is_exported_and_what_people_wrote_is_never_markup(project, furnished, kind):
    ids = {'story': [furnished['story']], 'matrix': [], 'test_case': [furnished['case']], 'suite': [furnished['suite']],
           'case': [furnished['test']], 'evidence': [furnished['run']]}[kind]
    html = FILE(project('representation.reports.export', kind=kind, ids=ids, format='html')).decode('utf-8')
    assert '<html' in html and 'Historia <script>' not in html and 'mal <b>' not in html


@pytest.mark.parametrize('format', ['html', 'md', 'docx'])
def test_the_evidence_of_a_run_says_what_happened_in_every_format(project, furnished, format):
    for record in (furnished['record'], furnished['run']):
        raw = FILE(project('execution.evidence_report.export', record_id=record, format=format))
        if format == 'docx':
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                assert b'mal' in z.read('word/document.xml')
        else:
            text = raw.decode('utf-8')
            assert 'mal' in text and (format == 'md' or 'mal <b>' not in text)      # what people wrote is never markup


def test_the_status_report_turns_with_what_failed(project, furnished, new_project):
    assert project('execution.status_report.get', days=14)['report']['rag']['level'] == 'red'
    assert new_project('Vacío')('execution.status_report.get', days=14)['report']['rag']['level'] == 'grey'
    for format in ('html', 'md', 'json'):
        assert FILE(project('execution.status_report.export', days=14, format=format))


def test_the_health_of_a_suite_and_of_a_test(project, furnished):
    for kind in ('suite', 'case'):
        target = furnished['suite' if kind == 'suite' else 'test']
        assert project('representation.health_reports.get', kind=kind, target_id=target)['data']


def test_a_template_of_the_team_is_a_copy_and_a_schema_in_use_gets_a_new_version(project, refused):
    with refused('PRECONDITION_FAILED'):
        project('representation.schemas.update', key='user_story', name='otro')
    mine = project('representation.schemas.clone', key='user_story', name='La nuestra')
    fields = [*mine['fields'], {'key': 'riesgo', 'label': 'Riesgo', 'type': 'STRING'}]
    assert project('representation.schemas.update', key=mine['key'], fields=fields)['new_version'] is False
    project('requirements.create', title='H', schema_ref=mine['key'], attributes={'riesgo': 'alto'})
    changed = project('representation.schemas.update', key=mine['key'], fields=mine['fields'])
    assert changed['new_version'] is True and 'riesgo' in str(changed['removed'])


def test_the_chromium_prints_a_pdf(project, furnished):
    pytest.importorskip('playwright')
    raw = FILE(project('execution.evidence_report.export', record_id=furnished['record'], format='pdf'))
    assert raw.startswith(b'%PDF')
