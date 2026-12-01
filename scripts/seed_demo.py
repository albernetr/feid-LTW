"""Seeds a workspace with a demo project that targets sample_app (python -m sample_app.server).

Usage: set FEID_QUALITY_HOME to an empty folder and run  python scripts/seed_demo.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
from feid_quality.bootstrap.installation import Installation  # noqa: E402
from feid_quality.platform.config.data_dir import feid_quality_data_dir  # noqa: E402

SPEC = '''openapi: 3.0.3
info: {title: Sample API, version: "1.0"}
paths:
  /health:
    get: {summary: Estado del servicio, responses: {"200": {description: ok, content: {application/json: {schema: {type: object, required: [status], properties: {status: {type: string}}}}}}}}
  /api/items:
    get: {summary: Listar items, responses: {"200": {description: ok}}}
    post: {summary: Crear item, responses: {"201": {description: creado}}}
'''


def seed(invoke, base_url='http://127.0.0.1:8765'):
    project = invoke('projects.create', {'name': 'Demo Sample App', 'description': 'Proyecto de ejemplo contra sample_app'})

    def call(capability, **payload):
        return invoke(capability, payload, project_id=project['id'])

    env = call('execution.environments.create', name='Local', base_url=base_url)['environment']
    component = call('test_items.components.register', name='Sample API', environment_ids=[env['id']])['item']
    call('test_items.components.contract.attach', test_item_id=component['id'], raw=SPEC)

    def case(title, kind, *steps):
        created = call('materialization.implementations.create', title=title, environment_id=env['id'],
                       steps=[{'kind': kind, 'technical': step} for step in steps])
        return created['implementation']['id']

    def request(title, method, path, assertions, **extra):
        return case(title, 'HTTP', {'method': method, 'path': path, 'assertions': assertions, **extra})
    health = request('Health OK', 'GET', '/health', [{'type': 'status', 'expected': 200}, {'type': 'json_equals', 'path': '$.status', 'expected': 'ok'}])
    login = request('Login', 'POST', '/api/login', [{'type': 'status', 'expected': 200}], body={'user': 'qa', 'password': 'qa-pass'},
                    extract=[{'name': 'token', 'source': 'json', 'path': '$.token'}])
    create = request('Crear item', 'POST', '/api/items', [{'type': 'status', 'expected': 201}, {'type': 'json_type', 'path': '$.id', 'expected': 'integer'}],
                     headers={'Authorization': 'Bearer {{token}}'}, body={'name': 'demo'})
    request('Sin token (401)', 'GET', '/api/items', [{'type': 'status', 'expected': 401}])
    in_browser = case('Login UI', 'UI',
                      {'action': 'navigate', 'url': '/login'},
                      {'action': 'fill', 'locator': {'by': 'label', 'value': 'Usuario'}, 'value': 'qa'},
                      {'action': 'fill', 'locator': {'by': 'label', 'value': 'Contraseña'}, 'value': 'qa-pass'},
                      {'action': 'click', 'locator': {'by': 'role', 'role': 'button', 'name': 'Entrar'}},
                      {'action': 'assert_text', 'locator': {'by': 'testid', 'value': 'msg'}, 'expected': 'Bienvenido qa'})
    flow = call('materialization.workflows.create', title='Smoke encadenado', environment_id=env['id'], on_failure='stop', retries=1,
                steps=[{'implementation_id': i} for i in (health, login, create, in_browser)])['workflow']
    call('execution.schedules.create', workflow_id=flow['id'], frequency='weekdays', time='07:30', timezone='America/Mexico_City')
    return project


if __name__ == '__main__':
    installation = Installation(feid_quality_data_dir())
    seed(installation.local)
    print('Demo creada en', installation.folder)
