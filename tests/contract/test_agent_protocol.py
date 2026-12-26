"""`ltw.spec/1`, `ltw.report/1`, `ltw.failure/1` and `ltw.spec_bundle/1` (AGENTS.md): from the command line and over HTTP."""
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import jsonschema
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from feid_quality.bootstrap.main import main
from feid_quality.entrypoints.agents import protocol
from feid_quality.entrypoints.http_api import agents as http_api

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def spec(sample_app, second_app):
    return {
        'format': 'ltw.spec/1', 'name': 'Humo', 'project': 'Agente demo', 'default_environment': 'identidad',
        'environments': [{'name': 'identidad', 'base_url': sample_app.url}, {'name': 'pedidos', 'base_url': second_app.url}],
        'cases': [
            {'name': 'login', 'method': 'POST', 'path': '/api/login', 'body': {'user': 'qa', 'password': 'qa-pass'},
             'assertions': [{'type': 'status', 'expected': 200}], 'extract': [{'name': 'token', 'source': 'json', 'path': '$.token'}]},
            {'name': 'crear pedido', 'method': 'POST', 'path': '/api/items', 'environment': 'pedidos', 'body': {},
             'assertions': [{'type': 'status', 'expected': 201}, {'type': 'json_equals', 'path': '$.name', 'expected': 'qa'}]},
            {'name': 'crear sin token', 'method': 'POST', 'path': '/api/items', 'environment': 'pedidos', 'body': {'name': 'x'},
             'assertions': [{'type': 'status', 'expected': 201}], 'tags': ['regresion'],
             'code_hints': {'files': ['src/orders/routes.py'], 'symbol': 'create_item'}}],
        'suites': [{'name': 'flujo', 'environment': 'identidad', 'on_failure': 'continue', 'steps': [
            {'case': 'login', 'alias': 'login'},
            {'case': 'crear pedido', 'alias': 'pedido', 'environment': 'pedidos', 'enrich': [
                {'action': 'set', 'target': 'headers', 'path': 'Authorization',
                 'source': {'type': 'template', 'value': 'Bearer {{@login:$.token}}'}},
                {'action': 'set', 'target': 'body', 'path': '$.name', 'source': {'type': 'step', 'step': 'login', 'path': '$.user.name'}}]}]}]}


def changed(spec, change):
    copy = json.loads(json.dumps(spec))
    change(copy)
    return copy


# --------------------------------------------------------------------------- what is valid

def test_the_schema_is_one_and_matches_the_published_one(agent):
    schema = protocol.schema(agent)
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema == json.loads((ROOT / 'docs/agent/ltw.spec.schema.json').read_text(encoding='utf-8'))
    example = json.loads((ROOT / 'docs/agent/example.spec.json').read_text(encoding='utf-8'))
    assert protocol.validate(agent, example)['valid']


@pytest.mark.parametrize('path, change', [
    ('$.cases[0].method', lambda s: s['cases'][0].update(method='FETCH')),
    ('$.cases[1].assertions[0].type', lambda s: s['cases'][1]['assertions'][0].update(type='status_code')),
    ('$.suites[0].steps[2].case', lambda s: s['suites'][0]['steps'].append({'case': 'no existe'})),
    ('$.cases[3].environment', lambda s: s['cases'].append({'name': 'otro', 'method': 'GET', 'path': '/', 'environment': 'nube'}))])
def test_each_error_says_where(agent, spec, path, change):
    found = protocol.validate(agent, changed(spec, change))
    assert not found['valid'] and path in [e['path'] for e in found['errors']], found['errors']


def test_a_literal_credential_is_warned_about(agent, spec):
    found = protocol.validate(agent, changed(spec, lambda s: s['cases'][0].update(headers={'Authorization': 'Bearer literal'})))
    assert any('Valor literal' in w['message'] for w in found['warnings'])


# --------------------------------------------------------------------------- what comes back

def test_a_run_crosses_modules_and_each_failure_stands_on_its_own(agent, spec, second_app):
    report = protocol.run(agent, spec, rerun_command='python run.py --run spec.json')
    assert report['format'] == 'ltw.report/1'
    assert {k: report['summary'][k] for k in ('status', 'total', 'passed', 'failed')} == {
        'status': 'failed', 'total': 3, 'passed': 2, 'failed': 1}
    assert second_app.server.items[-1]['name'] == 'qa'
    [failure] = report['failures']
    assert failure['format'] == 'ltw.failure/1' and failure['diagnosis']['category'] == 'auth'
    assert failure['response']['status'] == 401 and failure['where_to_look']['code_hints']['symbol'] == 'create_item'
    assert failure['repro']['curl'].startswith('curl') and failure['repro']['ltw'] == 'python run.py --run spec.json'
    assert 'sin debilitar' in failure['fix_goal'] and 'src/orders/routes.py' in failure['brief_markdown']
    assert 'qa-pass' not in json.dumps(report)
    xml = ET.fromstring(protocol.junit(report))
    assert xml.get('tests') == '3' and len(xml.findall('.//failure')) == 1


def test_sending_it_again_updates_by_name(agent, call, spec):
    protocol.run(agent, spec)
    protocol.run(agent, changed(spec, lambda s: s['cases'][0]['assertions'].append({'type': 'json_exists', 'path': '$.token'})))
    [project] = call('projects.list')['projects']
    found = call('materialization.implementations.list', {}, project['id'])['implementations']
    assert len(found) == 3 and len(call('materialization.workflows.list', {}, project['id'])['workflows']) == 1


# --------------------------------------------------------------------------- the command line

def run(*args, home):
    env = {k: v for k, v in os.environ.items() if not k.startswith('LTW_')} | {'FEID_QUALITY_HOME': str(home)}
    return subprocess.run([sys.executable, str(ROOT / 'run.py'), *map(str, args)], capture_output=True, env=env, cwd=home.parent)


def test_the_command_line_validates_runs_and_runs_again_what_failed(spec, tmp_path, home):
    file, report = tmp_path / 'spec.json', tmp_path / 'r.json'
    file.write_text(json.dumps(spec), encoding='utf-8')
    assert run('--validate', file, home=home).returncode == 0
    done = run('--run', file, '--report', report, '--md', tmp_path / 'f.md', '--junit', tmp_path / 'j.xml', home=home)
    assert done.returncode == 1 and '✗' in done.stdout.decode('utf-8')
    assert json.loads(report.read_text(encoding='utf-8'))['summary']['failed'] == 1
    assert 'crear sin token' in (tmp_path / 'f.md').read_text(encoding='utf-8') and (tmp_path / 'j.xml').exists()
    assert not home.exists()                                            # without --persist it leaves no trace
    again = run('--run', file, '--only-failed', report, '--report', report, home=home)
    assert again.returncode == 1 and json.loads(report.read_text(encoding='utf-8'))['summary']['total'] == 1


@pytest.mark.parametrize('content', ['{no es json', '[]', '{"format": "otra"}', None])
def test_what_cannot_be_run_exits_2(content, tmp_path, capsys):
    file = tmp_path / 'spec.json'
    if content is not None:
        file.write_text(content, encoding='utf-8')
    assert main(['--run', str(file)]) == 2


def test_other_commands(project, installation, sample_app, tmp_path, capsys):
    project('projects.active.set', project_id=project.id)
    assert main(['--check-storage']) == 0 and main(['--help']) == 0
    assert main(['--status-report', str(tmp_path / 'r.html'), '--project', 'proyecto']) == 0
    assert '<html' in (tmp_path / 'r.html').read_text(encoding='utf-8')
    assert main(['--status-report', str(tmp_path / 'r.txt')]) == 2 and main(['--explore']) == 2
    assert main(['--reset-workspace']) == 2
    assert main(['--reset-workspace', '--yes']) == 0
    assert installation.local('projects.list')['projects'] == []


# --------------------------------------------------------------------------- HTTP

@pytest.fixture
def api(agent, call):
    app = FastAPI()
    http_api.register(app, agent)
    client = TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
    return client, {'Authorization': f'Bearer {call("agents.token.get")["token"]}'}


def test_the_api_runs_and_gives_each_failure(api, spec):
    client, token = api
    assert client.get('/agent/v1/schema').status_code == 200
    report = client.post('/agent/v1/run', json=spec, headers=token).json()
    assert report['summary']['failed'] == 1
    run_id = next(r['run_id'] for r in report['results'] if r['status'] == 'failed')
    assert client.get(f'/agent/v1/failures/{run_id}', headers=token).json()['format'] == 'ltw.failure/1'
    assert '## ' in client.get(f'/agent/v1/failures/{run_id}?format=md', headers=token).text
    assert client.get('/agent/v1/failures/no', headers=token).status_code == 404


def test_the_api_is_only_for_this_machine_and_with_its_token(api, spec, agent):
    client, token = api
    assert client.post('/agent/v1/run', json=spec).status_code == 401
    assert client.post('/agent/v1/run', json=spec, headers={**token, 'Host': 'otro.sitio'}).status_code == 403
    away = FastAPI()
    http_api.register(away, agent)
    assert TestClient(away, base_url='http://127.0.0.1', client=('10.0.0.9', 1)).post('/agent/v1/run', json=spec, headers=token).status_code == 403
    assert client.post('/agent/v1/run', content='{no', headers=token).status_code == 400
    assert client.post('/agent/v1/run', json={'format': 'x'}, headers=token).status_code == 422
    assert client.post('/agent/v1/validate', content=b' ' * (5 * 1024 * 1024 + 1), headers=token).status_code == 413
    codes = [client.post('/agent/v1/validate', json={}, headers={'Authorization': 'Bearer no'}).status_code for _ in range(12)]
    assert codes[-1] == 429


# --------------------------------------------------------------------------- the planning document

BUNDLE = {'format': 'ltw.spec_bundle/1', 'project': 'Plan', 'stories': [{
    'title': 'Recuperar', 'as_a': 'persona', 'priority': 'high', 'criteria': [{'text': 'c1'}, {'text': 'c2'}],
    'test_cases': [{'title': 'Con correo válido', 'steps': [{'action': 'a', 'expected': 'e'}], 'type': 'functional'}]}]}


def test_the_document_updates_by_code_and_keeps_what_it_does_not_bring(agent, call):
    protocol.import_bundle(agent, BUNDLE)
    [project] = call('projects.list')['projects']
    pid = project['id']
    call('requirements.codes.configure', {'artifact_type': 'REQUIREMENT', 'prefix': 'HU'}, pid)
    before = call('requirements.list', {}, pid)['requirements'][0]
    assert before['code'] == 'HU-001'
    protocol.import_bundle(agent, {**BUNDLE, 'stories': [{'title': 'Otro título', 'code': 'HU-001'}]})
    [after] = call('requirements.list', {}, pid)['requirements']
    assert (after['title'], after['attributes']['as_a']) == ('Otro título', 'persona')
    assert [c['id'] for c in after['criteria']] == [c['id'] for c in before['criteria']]
    exported = protocol.export_bundle(agent, 'plan')['stories'][0]
    assert exported['code'] == 'HU-001' and exported['criteria'][0]['status'] == 'pending' and exported['test_cases']


def test_the_document_is_all_or_nothing_and_never_changes_what_a_person_approved(agent, call):
    protocol.import_bundle(agent, BUNDLE)
    pid = call('projects.list')['projects'][0]['id']
    story = call('requirements.list', {}, pid)['requirements'][0]
    call('requirements.approve', {'requirement_id': story['id']}, pid)
    with pytest.raises(protocol.Rejected) as why:
        protocol.import_bundle(agent, {**BUNDLE, 'stories': [{'title': 'Nueva'}, {**BUNDLE['stories'][0], 'priority': 'low'}]})
    assert why.value.errors[0]['path'] == '$.stories[1]'
    assert [r['title'] for r in call('requirements.list', {}, pid)['requirements']] == ['Recuperar']


def test_a_spec_carries_what_each_header_is_for_and_whether_to_follow_redirects(agent, call, spec):
    def describe(s):
        s['cases'][0].update(descriptions={'headers': {'X-Debe': 'no está: se descarta'}}, follow_redirects=True)
        s['cases'][0].setdefault('headers', {})['X-Tenant'] = 'acme'
        s['cases'][0]['descriptions']['headers']['X-Tenant'] = 'el cliente'
    protocol.run(agent, changed(spec, describe))
    [project] = call('projects.list')['projects']
    first = next(i for i in call('materialization.implementations.list', {}, project['id'])['implementations']
                 if i['title'] == spec['cases'][0]['name'])
    technical = first['steps'][0]['technical']
    assert technical['descriptions'] == {'headers': {'X-Tenant': 'el cliente'}} and technical['follow_redirects'] is True
