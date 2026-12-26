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


# --------------------------------------------------------------------------- what is being written

def layout(*fields, **more):
    return {'body': [{'id': 'g', 'kind': 'CONTAINER', 'attributes': {'label': 'General'}, 'children': [
        {'id': f'f-{key}', 'kind': 'FIELD', 'children': [], 'attributes': {'field_key': key, 'label': key, **attributes}}
        for key, attributes in fields]}], **more}


def draft(project, **fields):
    return project('representation.specification_reports.draft', **fields)['html']


def test_what_is_being_written_is_drawn_whatever_its_fields_are_and_is_never_markup(project):
    key = project('representation.schemas.create', artifact_type='REQUIREMENT', name='Todo', capture_layout=layout(
        ('title', {}), ('content', {}), ('priority', {}), ('criteria', {}), ('points', {}), ('done', {}), ('empty', {}),
        ('list', {'field_type': 'bullet_list'}), ('checks', {'field_type': 'checklist'}), ('free', {}), ('rows', {'field_type': 'table'})),
        fields=[{'key': 'points', 'label': 'p', 'type': 'INTEGER'}, {'key': 'done', 'label': 'd', 'type': 'BOOLEAN'},
                {'key': 'empty', 'label': 'e'}, {'key': 'list', 'label': 'l', 'type': 'LIST'},
                {'key': 'checks', 'label': 'c', 'type': 'LIST'}, {'key': 'free', 'label': 'f', 'type': 'ARRAY', 'item_type': 'INTEGER'},
                {'key': 'rows', 'label': 'r', 'type': 'DICTIONARY', 'properties': [{'key': 'headers', 'label': 'h', 'type': 'LIST'}]}])['key']
    written = draft(project, kind='story', schema_ref=key, description='<b>libre</b>', priority='HIGH', attributes={
        'points': 5, 'done': True, 'empty': '', 'list': [{'text': 'viñeta', 'done': False}], 'checks': [{'text': 'casilla', 'done': True}],
        'free': [1, 2], 'rows': {'headers': ['col'], 'rows': [['celda']]}},
        criteria=[{'code': 'CA-1', 'text': 'válido', 'given': 'una cuenta', 'when': 'entra', 'then': 've'}])
    for said in ('&lt;b&gt;libre', 'Alta', '>5<', 'Sí', 'viñeta', 'casilla', 'celda', 'CA-1', 'Dado una cuenta, cuando entra, entonces ve'):
        assert said in written, said
    assert '<b>libre' not in written and 'empty' not in written
    assert draft(project, kind='story', schema_ref=key, priority=None) == ''


def test_a_test_case_shows_of_its_story_what_its_schema_asks_for(project, new_project, refused):
    story = project('requirements.create', title='Historia', schema_ref='user_story', attributes={'as_a': 'cajera', 'i_want': 'cobrar'},
                    criteria=[{'text': 'uno'}, {'text': 'dos'}])
    key = project('representation.schemas.create', artifact_type='TEST_SPECIFICATION', name='Con historia', fields=[],
                  capture_layout=layout(('preconditions', {}), ('steps', {}), linked_story_fields={'user_story': ['as_a']}))['key']
    written = draft(project, kind='test_case', schema_ref=key, requirement_id=story['id'], preconditions='abierta',
                    criterion_ids=[story['criteria'][1]['id']], steps=[{'action': 'pagar', 'expected': 'recibo'}, {'action': ''}])
    for said in ('Historia', 'cajera', 'dos', 'abierta', 'pagar', 'recibo'):
        assert said in written, said
    assert 'uno' not in written and 'cobrar' not in written
    other = new_project('Otro')('requirements.create', title='Ajena')
    assert 'Ajena' not in draft(project, kind='test_case', schema_ref=key, requirement_id=other['id'])
    with refused('VALIDATION_ERROR'):
        draft(project, kind='story', schema_ref='nada')


def test_a_criterion_is_met_when_what_verifies_it_ran_and_passed(project, furnished, sample_app):
    story = project('requirements.get', requirement_id=furnished['story'])
    covered = lambda: project('test_design.specifications.coverage', requirement_id=story['id'])['met_criteria']      # noqa: E731
    assert covered() == []
    env = project.environment(sample_app.url, name='otro')
    good = project.http('bien', 'GET', '/health', OK, environment=env)
    spec = project('test_design.specifications.get', specification_id=furnished['case'])
    project('test_design.specifications.save', specification_id=spec['id'], specification={
        'title': spec['title'], 'verifies': {'requirement_id': story['id'], 'criterion_ids': spec['criterion_ids']}},
        automation={'linked_implementation_id': good, 'steps': []})
    project.run(good)
    assert covered() == [story['criteria'][0]['id']]
