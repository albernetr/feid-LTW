"""E6.2a: a test specification's implementation — each technical step tied to the test step it carries out; it
IMPLEMENTS a version of the specification and shows when it fell behind."""

import pytest

from feid_quality.bootstrap.runtime import build_runtime
from feid_quality.capabilities import CapabilityError
from feid_quality.modules.governance.api import Actor, ActorKind
from feid_quality.platform.persistence.engine import memory_url

HUMAN = Actor('human-1', ActorKind.HUMAN, 'Tester')


@pytest.fixture
def rt():
    runtime = build_runtime(memory_url())
    runtime.pid = runtime.pipeline.invoke('projects.create', {'name': 'P'}, actor=HUMAN)['id']
    return runtime


def call(rt, capability, payload=None, actor=HUMAN, **kwargs):
    return rt.pipeline.invoke(capability, payload, actor=actor, project_id=rt.pid, **kwargs)


def _spec(rt):
    spec = call(rt, 'test_design.specifications.create', {'title': 'S', 'steps': [{'action': 'a'}, {'action': 'b'}]})
    return spec, [s['id'] for s in spec['steps']]


def save(rt, spec, steps, **extra):
    return call(rt, 'materialization.implementations.save_for_specification',
                {'specification_id': spec['id'], 'steps': steps, **extra})['implementation']


def test_steps_follow_the_specification_and_a_trial_proof_is_not_a_new_version(rt):
    spec, (a, b) = _spec(rt)
    first = save(rt, spec, [{'test_step_id': b, 'kind': 'HTTP', 'technical': {'method': 'POST', 'path': '/x'}},
                            {'test_step_id': a, 'kind': 'MANUAL'}, {'test_step_id': 'not-a-step', 'kind': 'HTTP'}])
    assert [s['test_step_id'] for s in first['steps']] == [b] and first['kind'] == 'HTTP' and first['automated']
    proven = dict(first['steps'][0]['technical'], last_run_status='passed')
    again = save(rt, spec, [{'test_step_id': b, 'kind': 'HTTP', 'technical': proven}])
    assert again['version'] == 1 and again['steps'][0]['technical']['last_run_status'] == 'passed'
    changed = save(rt, spec, [{'test_step_id': b, 'kind': 'HTTP', 'technical': {'method': 'GET', 'path': '/x'}}])
    assert changed['version'] == 2 and changed['steps'][0]['id'] == first['steps'][0]['id']


def test_it_shows_when_the_specification_moved_on(rt):
    spec, (a, _) = _spec(rt)
    save(rt, spec, [{'test_step_id': a, 'kind': 'UI', 'technical': {'action': 'click'}}])
    call(rt, 'test_design.specifications.update', {'specification_id': spec['id'], 'title': 'S2'})
    found = call(rt, 'materialization.implementations.for_specification', {'specification_id': spec['id']})
    assert found['outdated'] and found['implementation']['specification_version'] == 1
    with pytest.raises(CapabilityError):   # a browser step needs an action
        save(rt, spec, [{'test_step_id': a, 'kind': 'UI', 'technical': {}}])


def test_nothing_to_carry_out_means_no_implementation_and_it_goes_with_its_specification(rt):
    spec, (a, _) = _spec(rt)
    save(rt, spec, [{'test_step_id': a, 'kind': 'HTTP'}])
    assert save(rt, spec, [{'test_step_id': a, 'kind': 'MANUAL'}]) is None
    save(rt, spec, [{'test_step_id': a, 'kind': 'HTTP'}])
    call(rt, 'test_design.specifications.delete', {'specification_id': spec['id']})
    assert call(rt, 'materialization.implementations.list')['implementations'] == []


def create(rt, **fields):
    return call(rt, 'materialization.implementations.create', fields)['implementation']


def test_a_saved_request_needs_only_a_name_and_becomes_a_test_with_an_assertion(rt):
    request = create(rt, title='GET usuarios', steps=[{'technical': {'method': 'get', 'path': '/users'}}])
    assert request['standalone'] and not request['own'] and request['kind'] == 'HTTP' and request['version'] == 1
    assert request['steps'][0]['technical']['method'] == 'GET' and request['steps'][0]['test_step_id'] is None
    step = request['steps'][0]
    tested = call(rt, 'materialization.implementations.update', {
        'implementation_id': request['id'],
        'steps': [{'id': step['id'], 'technical': {**step['technical'], 'assertions': [{'type': 'status', 'expected': 200}]}}],
    })['implementation']
    assert tested['version'] == 2 and tested['steps'][0]['id'] == step['id'] and tested['title'] == 'GET usuarios'
    with pytest.raises(CapabilityError):   # an assertion the catalog does not know
        call(rt, 'materialization.implementations.update', {'implementation_id': request['id'], 'steps': [
            {'technical': {'method': 'GET', 'path': '/x', 'assertions': [{'type': 'magic'}]}}]})
    with pytest.raises(CapabilityError):   # a name is the only thing it needs
        create(rt, title=' ')
    # exploration state is kept with it but never makes a version
    kept = call(rt, 'materialization.implementations.update', {'implementation_id': request['id'],
                                                             'attributes': {'chat_session': {'messages': [1]}}})
    assert kept['implementation']['version'] == 2 and kept['implementation']['attributes']['chat_session']


def test_a_standalone_implementation_may_implement_a_specification_and_outlives_it(rt):
    spec, (a, b) = _spec(rt)
    request = create(rt, title='Login', specification_id=spec['id'],
                     steps=[{'test_step_id': b, 'technical': {'method': 'POST', 'path': '/login'}}])
    assert request['specification_version'] == 1 and request['steps'][0]['test_step_id'] == b
    found = call(rt, 'materialization.implementations.for_specification', {'specification_id': spec['id']})
    assert found['implementation'] is None and [i['id'] for i in found['implementing']] == [request['id']]
    with pytest.raises(CapabilityError):   # its own implementation changes only from the specification
        call(rt, 'materialization.implementations.delete',
             {'implementation_id': save(rt, spec, [{'test_step_id': a, 'kind': 'HTTP'}])['id']})
    call(rt, 'test_design.specifications.delete', {'specification_id': spec['id']})
    left = call(rt, 'materialization.implementations.list')['implementations']
    assert [i['id'] for i in left] == [request['id']] and left[0]['standalone']
    assert left[0]['steps'][0]['test_step_id'] is None
    call(rt, 'materialization.implementations.delete', {'implementation_id': request['id']})
    assert call(rt, 'materialization.implementations.list')['implementations'] == []


def test_saving_what_did_not_change_keeps_the_version(rt):
    request = create(rt, title='Salud', steps=[{'technical': {'method': 'GET', 'path': '/health',
                                                              'assertions': [{'type': 'status', 'expected': 200}]}}])
    step = request['steps'][0]
    again = call(rt, 'materialization.implementations.update', {
        'implementation_id': request['id'], 'title': 'Salud',
        'steps': [{'id': step['id'], 'technical': step['technical']}]})['implementation']
    assert again['version'] == 1      # Guardar (or Ctrl+S) on an unchanged test is not a new version
    changed = call(rt, 'materialization.implementations.update', {'implementation_id': request['id'], 'title': 'Salud 2'})
    assert changed['implementation']['version'] == 2


def test_a_request_says_what_each_header_query_and_variable_is_for(rt):
    request = create(rt, title='Con descripciones', steps=[{'technical': {
        'method': 'GET', 'path': '/items', 'headers': {'X-Tenant': 'acme'}, 'query': {'page': '1'},
        'descriptions': {'headers': {'X-Tenant': 'el cliente', 'Otro': 'no está en la petición'},
                         'query': {'page': '  '}}}}])
    technical = request['steps'][0]['technical']
    assert technical['descriptions'] == {'headers': {'X-Tenant': 'el cliente'}}   # only what says something, of what is there
    plain = create(rt, title='Sin descripciones', steps=[{'technical': {'method': 'GET', 'path': '/x'}}])
    assert 'descriptions' not in plain['steps'][0]['technical']                   # what already exists does not change


def test_a_row_switched_off_is_kept_with_the_test_and_never_sent(rt):
    request = create(rt, title='Con filas apagadas', steps=[{'technical': {
        'method': 'GET', 'path': '/items', 'headers': {'Accept': 'application/json'},
        'disabled': {'headers': {'X-Debug': '1'}, 'otra': {'x': 'y'}},
        'descriptions': {'headers': {'X-Debug': 'solo para depurar'}}}}])
    technical = request['steps'][0]['technical']
    assert technical['headers'] == {'Accept': 'application/json'}           # what is sent
    assert technical['disabled'] == {'headers': {'X-Debug': '1'}}           # kept apart, only known sections
    assert technical['descriptions'] == {'headers': {'X-Debug': 'solo para depurar'}}


def test_a_body_keeps_its_kind_and_json_stays_as_it_was(rt):
    def technical(**fields):
        return create(rt, title=str(fields), steps=[{'technical': {'method': 'POST', 'path': '/x', **fields}}])['steps'][0]['technical']
    assert technical(body={'a': 1}) == technical(body={'a': 1}, body_mode='json') and 'body_mode' not in technical(body={'a': 1})
    assert technical(body_mode='form', body={'a': 1})['body'] == {'a': '1'}
    assert technical(body_mode='xml', body='<a/>')['body'] == '<a/>'
    assert technical(body_mode='graphql', body={'query': '{ yo }'})['body'] == {'query': '{ yo }', 'variables': {}}
    assert technical(body_mode='none', body='ignorado')['body'] is None
    for wrong in ({'body_mode': 'soap'}, {'body_mode': 'text', 'body': {'no': 'texto'}},
                  {'body_mode': 'multipart', 'body': [{'value': 'sin nombre'}]}):
        with pytest.raises(CapabilityError):
            technical(**wrong)
