"""WB-10 (Q-024): a collection of another API client becomes a collection of the bench whose items run against
environments of the project — reused by base URL, never as components — and no credential value enters."""
import base64
import io
import json
import zipfile

import pytest

from feid_quality.entrypoints.web.shared.request_draft import request_of


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def _zip(files: dict) -> str:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        for name, text in files.items():
            z.writestr(name, text)
    return _b64(buffer.getvalue())


def _postman(url):
    collection = {'info': {'name': 'Tienda', 'schema': 'https://schema.getpostman.com/json/collection/v2.1.0/'},
                  'variable': [{'key': 'baseUrl', 'value': url}, {'key': 'cliente', 'value': 'acme'}],
                  'item': [{'name': 'Items', 'item': [
                      {'name': 'Listar', 'request': {
                          'method': 'GET', 'url': '{{baseUrl}}/api/items?c={{cliente}}',
                          'auth': {'type': 'bearer', 'bearer': [{'key': 'token', 'value': '{{token}}'}]}}},
                      {'name': 'Básico', 'request': {
                          'method': 'GET', 'url': '{{baseUrl}}/basic',
                          'auth': {'type': 'basic', 'basic': [{'key': 'username', 'value': 'qa'},
                                                              {'key': 'password', 'value': 'qa-pass'}]}}}]}]}
    environment = {'name': 'QA', 'values': [{'key': 'baseUrl', 'value': url, 'enabled': True},
                                            {'key': 'token', 'value': 'tok-abc123', 'type': 'secret', 'enabled': True}]}
    return _zip({'tienda.postman_collection.json': json.dumps(collection),
                 'qa.postman_environment.json': json.dumps(environment)})


def _send(project, call, item, collection_id):
    request = request_of(item['request'])
    return call('execution.requests.send', {'request': request, 'collection_id': collection_id}, project.id)['result']


def test_a_postman_collection_with_its_environment_runs_without_any_credential_inside(project, call, sample_app):
    env = project.environment(sample_app.url, name='Local')         # the same base URL: reused, not duplicated
    preview = project('exploration.collections.import_preview', content_base64=_postman(sample_app.url))
    assert (preview['format'], preview['requests'], preview['folders']) == ('Postman', 2, 1)
    [destination] = preview['destinations']
    assert destination['action'] == 'reuse' and destination['environment_id'] == env
    assert set(preview['secrets']) == {'TOKEN', 'TIENDA_BASICO_PASSWORD'}
    assert not any(project('execution.environments.list')['environments'][0]['variables'].values())  # nothing yet

    done = project('exploration.collections.import', content_base64=_postman(sample_app.url))
    assert done['items'] == 2 and done['reused_environments'] == ['Local'] and not done['created_environments']
    [collection] = [c for c in project('exploration.collections.list', full=True)['collections']
                    if c['id'] == done['collection_id']]
    assert collection['variables'] == {'cliente': 'acme'} and collection['shared']
    stored = json.dumps(collection)
    assert 'tok-abc123' not in stored and 'qa-pass' not in stored
    listed, basic = collection['items']
    assert listed['folder'] == 'Items' and listed['request']['url'] == '/api/items'
    assert listed['request']['auth'] == {'type': 'bearer', 'secret': 'TOKEN'}

    call('governance.secrets.store', name='TOKEN', value='tok-abc123')
    call('governance.secrets.store', name='TIENDA_BASICO_PASSWORD', value='qa-pass')
    assert _send(project, call, listed, collection['id'])['http_status'] == 200     # {{cliente}}: the collection's
    assert _send(project, call, basic, collection['id'])['http_status'] == 200


def test_an_insomnia_export_brings_its_environments_as_environments_of_the_project(project, sample_app):
    export = {'_type': 'export', '__export_format': 4, 'resources': [
        {'_id': 'wrk', '_type': 'workspace', 'name': 'Insomnio'},
        {'_id': 'env', '_type': 'environment', 'parentId': 'wrk', 'name': 'Base', 'data': {}},
        {'_id': 'qa', '_type': 'environment', 'parentId': 'env', 'name': 'QA',
         'data': {'base_url': sample_app.url, 'quien': 'mundo'}},
        {'_id': 'fld', '_type': 'request_group', 'parentId': 'wrk', 'name': 'Eco'},
        {'_id': 'r1', '_type': 'request', 'parentId': 'fld', 'name': 'Eco form', 'method': 'POST',
         'url': '{{ _.base_url }}/echo', 'body': {'mimeType': 'application/x-www-form-urlencoded',
                                                   'params': [{'name': 'a', 'value': '{{ _.quien }}'}]},
         'headers': [], 'parameters': [], 'authentication': {}}]}
    done = project('exploration.collections.import', content_base64=_b64(json.dumps(export).encode()))
    assert done['created_environments'] == ['QA']
    created = next(e for e in project('execution.environments.list')['environments'] if e['name'] == 'QA')
    assert created['base_url'] == sample_app.url and created['variables'] == {'quien': 'mundo'}


def test_a_har_keeps_the_calls_once_and_turns_a_seen_token_into_a_secret_to_create(project, sample_app):
    def entry(url, kind='xhr', method='GET', headers=()):
        return {'_resourceType': kind, 'request': {'method': method, 'url': url, 'headers': list(headers),
                                                   'queryString': []}, 'response': {'status': 200, 'content': {}}}
    har = {'log': {'entries': [
        entry(f'{sample_app.url}/api/items', headers=[{'name': 'Authorization', 'value': 'Bearer tok-abc123'},
                                                      {'name': 'User-Agent', 'value': 'Chrome'}]),
        entry(f'{sample_app.url}/api/items'),
        entry(f'{sample_app.url}/logo.png', kind='image'),
        entry('https://cdn.example.com/lib.js', kind='script'),
        entry('https://analytics.example.com/collect', method='POST')]}}
    preview = project('exploration.collections.import_preview', content_base64=_b64(json.dumps(har).encode()))
    assert preview['requests'] == 2
    actions = {d['base_url']: d['action'] for d in preview['destinations']}
    assert actions[sample_app.url] == 'create' and actions['https://analytics.example.com'] == 'none'
    assert any('repetidas' in w for w in preview['warnings'])
    done = project('exploration.collections.import', content_base64=_b64(json.dumps(har).encode()))
    [collection] = [c for c in project('exploration.collections.list', full=True)['collections']
                    if c['id'] == done['collection_id']]
    assert 'tok-abc123' not in json.dumps(collection) and 'Chrome' not in json.dumps(collection)
    analytics = next(i for i in collection['items'] if 'analytics' in i['request']['url'])
    assert analytics['request']['url'] == 'https://analytics.example.com/collect' and not analytics['request']['env_id']


def test_a_bruno_folder_comes_with_its_folders_bodies_and_environments(project, sample_app):
    files = {
        'tienda/bruno.json': json.dumps({'version': '1', 'name': 'Tienda Bruno'}),
        'tienda/environments/Local.bru': f'vars {{\n  host: {sample_app.url}\n}}\nvars:secret [\n  clave\n]\n',
        'tienda/eco/crear.bru': ('meta {\n  name: Crear\n  seq: 1\n}\n\npost {\n  url: {{host}}/echo\n  body: json\n'
                                 '  auth: none\n}\n\nheaders {\n  X-Uno: 1\n  ~X-Apagado: 2\n}\n\nbody:json {\n'
                                 '  {\n    "nombre": "x"\n  }\n}\n'),
    }
    preview = project('exploration.collections.import_preview', content_base64=_zip(files))
    assert (preview['format'], preview['title'], preview['environments']) == ('Bruno', 'Tienda Bruno', ['Local'])
    done = project('exploration.collections.import', content_base64=_zip(files))
    [collection] = [c for c in project('exploration.collections.list', full=True)['collections']
                    if c['id'] == done['collection_id']]
    [item] = collection['items']
    assert item['folder'] == 'eco' and json.loads(item['request']['body']) == {'nombre': 'x'}
    assert [h['on'] for h in item['request']['headers']] == [True, False]
    assert 'CLAVE' in done['secrets']


def test_what_is_not_a_collection_is_said(project):
    with pytest.raises(Exception, match='No se reconoce'):
        project('exploration.collections.import_preview', content_base64=_b64(b'{"hola": 1}'))


def test_an_imported_item_knows_its_collections_variables_and_finds_its_component(project, call, sample_app):
    env = project.environment(sample_app.url, name='Local')
    done = project('exploration.collections.import', content_base64=_postman(sample_app.url))
    [collection] = [c for c in project('exploration.collections.list', full=True)['collections']
                    if c['id'] == done['collection_id']]
    listed = collection['items'][0]
    found = call('execution.requests.placeholders', {'request': request_of(listed['request']),
                                                      'collection_id': collection['id']}, project.id)
    assert 'cliente' in found['defined'] and not found['missing']
    component = project('test_items.components.register', name='Items API', environment_ids=[env])['item']
    project('test_items.components.operations.add', test_item_id=component['id'], method='GET', path='/api/items')
    suggested = project('test_items.components.suggest', method='GET', path='/api/items', environment_id=env)
    assert suggested['component_id'] == component['id'] and suggested['operation'] == 'GET /api/items'
    assert project('test_items.components.suggest', method='POST', path='/otra')['component_id'] is None


# --------------------------------------------------------------------------- WB-11: the other way

def _unzip(content_base64: str) -> dict:
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(content_base64))) as z:
        return {n: z.read(n).decode('utf-8') for n in z.namelist()}


@pytest.mark.parametrize('fmt', ['postman', 'bruno'])
def test_a_collection_goes_to_another_client_and_comes_back_the_same(project, call, sample_app, fmt):
    project.environment(sample_app.url, name='Local')
    done = project('exploration.collections.import', content_base64=_postman(sample_app.url))
    exported = project('exploration.collections.export_client', collection_id=done['collection_id'], format=fmt)
    assert exported['requests'] == 2 and exported['filename'].endswith('.zip')
    files = _unzip(exported['content_base64'])
    text = json.dumps(files)
    assert 'tok-abc123' not in text and 'qa-pass' not in text
    assert sample_app.url in text and '{{baseUrl}}/api/items' in text      # its environment, as a variable
    back = project('exploration.collections.import_preview', content_base64=exported['content_base64'])
    assert (back['requests'], back['folders'], back['environments']) == (2, 1, ['Local'])
    assert {'TOKEN', 'TIENDA_BASICO_PASSWORD'} <= set(back['secrets'])


def test_the_api_tests_of_a_project_go_with_their_rules_as_tests(project, sample_app):
    env = project.environment(sample_app.url, name='Local')
    project.http('salud', 'GET', '/health', {'type': 'status', 'expected': 200},
                 {'type': 'json_equals', 'path': '$.status', 'expected': 'ok'},
                 {'type': 'json_schema', 'schema': {'type': 'object'}}, environment=env,
                 auth={'type': 'bearer', 'secret': 'TOKEN'})
    bruno = project('materialization.implementations.export_client', format='bruno')
    files = _unzip(bruno['content_base64'])
    [request] = [t for n, t in files.items() if n.endswith('salud.bru')]
    assert 'expect(res.getStatus()).to.eql(200);' in request and 'expect(res.getBody().status).to.eql("ok");' in request
    assert 'auth:bearer' in request and 'token: {{TOKEN}}' in request
    assert any('json_schema' in w for w in bruno['warnings'])
    postman = project('materialization.implementations.export_client', format='postman')
    [collection] = [json.loads(t) for n, t in _unzip(postman['content_base64']).items() if 'collection' in n]
    exec_lines = '\n'.join(collection['item'][0]['event'][0]['script']['exec'])
    assert 'pm.expect(pm.response.code).to.eql(200);' in exec_lines


def test_folders_nest_move_rename_and_go_without_deleting_anything(project):
    """WB-17: nested folders; an item moves into one (and before another); a folder is renamed, moved or removed —
    what it had goes up, never away."""
    collection = project('exploration.collections.create', title='Carpetas', shared=True)['collection']
    cid = collection['id']

    def add(title, folder=''):
        return project('exploration.collections.items.add', collection_id=cid, title=title, folder=folder,
                       request={'method': 'GET', 'url': '/x'})['item']['id']
    a, b, c = add('a', 'Usuarios'), add('b', 'Usuarios / Admin'), add('c')

    def state():
        found = next(x for x in project('exploration.collections.list')['collections'] if x['id'] == cid)
        return found['folders'], [(i['title'], i['folder']) for i in sorted(found['items'], key=lambda i: i['position'])]
    project('exploration.collections.folders.create', collection_id=cid, path='Pedidos / Vacía')
    assert state()[0] == ['Pedidos', 'Pedidos / Vacía', 'Usuarios', 'Usuarios / Admin']
    project('exploration.collections.items.move', item_id=c, folder='Pedidos / Vacía')
    project('exploration.collections.items.move', item_id=b, folder='Usuarios', before_id=a)
    assert state()[1] == [('b', 'Usuarios'), ('a', 'Usuarios'), ('c', 'Pedidos / Vacía')]
    project('exploration.collections.folders.rename', collection_id=cid, path='Pedidos', name='Órdenes')
    project('exploration.collections.folders.move', collection_id=cid, path='Órdenes', into='Usuarios')
    assert ('c', 'Usuarios / Órdenes / Vacía') in state()[1]
    with pytest.raises(Exception, match='sí misma'):
        project('exploration.collections.folders.move', collection_id=cid, path='Usuarios', into='Usuarios / Órdenes')
    project('exploration.collections.folders.delete', collection_id=cid, path='Usuarios')
    folders, items = state()
    assert sorted(items) == [('a', ''), ('b', ''), ('c', 'Órdenes / Vacía')] and 'Usuarios' not in folders


def test_one_search_finds_tests_flows_collections_and_history(project, call, sample_app):
    """WB-19 (Ctrl+K): by name, method, address, folder or collection; the name first."""
    env = project.environment(sample_app.url)
    test = project.http('Listar pedidos', 'GET', '/api/orders', {'type': 'status', 'expected': 200}, environment=env)
    project.flow('Flujo de pedidos', {'alias': 'a', 'implementation_id': test}, environment=env)
    collection = project('exploration.collections.create', title='Integración', shared=True)['collection']
    project('exploration.collections.items.add', collection_id=collection['id'], title='Crear pedido', folder='Pedidos',
            request={'method': 'POST', 'url': '/api/orders'})
    project('exploration.records.add', kind='HTTP', request={'method': 'GET', 'url': '/health'}, response={},
            summary={'key': f'GET {sample_app.url}/health', 'name': '', 'status': 'passed'})
    hits = project('exploration.search', query='pedido')['hits']
    assert [(h['kind'], h['title']) for h in hits] == [('test', 'Listar pedidos'), ('flow', 'Flujo de pedidos'),
                                                       ('collection_item', 'Crear pedido')]
    assert project('exploration.search', query='flujo')['hits'][0]['title'] == 'Flujo de pedidos'   # name first
    by_address = project('exploration.search', query='api/orders')['hits']
    assert {h['title'] for h in by_address} == {'Listar pedidos', 'Crear pedido'}
    [record] = project('exploration.search', query='health')['hits']
    assert record['kind'] == 'record' and record['record']['id']


def test_documentation_goes_with_items_folders_and_collections(project, sample_app):
    """WB-18: Markdown of an item, a folder and the collection — imported, kept, exported to another client and to
    a document."""
    collection = {'info': {'name': 'Documentada', 'description': '# Para qué\nPruebas de **pedidos**.',
                           'schema': 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json'},
                  'item': [{'name': 'Pedidos', 'description': 'Lo de *pedidos*.', 'item': [
                      {'name': 'Listar', 'request': {'method': 'GET', 'url': f'{sample_app.url}/api/items',
                                                     'description': '- devuelve todos\n- sin filtro'}}]}]}
    done = project('exploration.collections.import', content_base64=_b64(json.dumps(collection).encode()))
    found = next(c for c in project('exploration.collections.list', full=True)['collections']
                 if c['id'] == done['collection_id'])
    assert found['description'].startswith('# Para qué') and found['folder_docs'] == {'Pedidos': 'Lo de *pedidos*.'}
    assert found['items'][0]['note'] == '- devuelve todos\n- sin filtro'

    project('exploration.collections.folders.rename', collection_id=found['id'], path='Pedidos', name='Órdenes')
    renamed = next(c for c in project('exploration.collections.list')['collections'] if c['id'] == found['id'])
    assert renamed['folder_docs'] == {'Órdenes': 'Lo de *pedidos*.'}           # it goes with its folder

    files = _unzip(project('exploration.collections.export_client', collection_id=found['id'],
                           format='bruno')['content_base64'])
    assert any(n.endswith('Órdenes/folder.bru') and 'Lo de *pedidos*.' in t for n, t in files.items())
    assert any(n.endswith('collection.bru') and 'Para qué' in t for n, t in files.items())
    back = project('exploration.collections.import_preview', content_base64=_zip(files))
    assert back['requests'] == 1

    full = next(c for c in project('exploration.collections.list', full=True)['collections'] if c['id'] == found['id'])
    document = project('exploration.collections.export', format='md', collection={
        'title': full['title'], 'description': full['description'], 'folder_docs': full['folder_docs'],
        'items': [{'title': i['title'], 'request': i['request'], 'note': i['note'], 'folder': i['folder']}
                  for i in full['items']]})
    text = base64.b64decode(document['content_base64']).decode('utf-8')
    assert 'Carpeta: Órdenes' in text and 'devuelve todos' in text and 'Para qué' in text and '**' not in text
