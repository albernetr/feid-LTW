"""The failure brief of a browser test: the step that broke, the steps around it, where the page ended and the evidence."""
from feid_quality.modules.execution.application import failure_report

STEPS = [{'action': 'navigate', 'url': '/login'},
         {'action': 'click', 'locator': {'by': 'role', 'role': 'button', 'name': 'Ingresar', 'value': ''}},
         {'action': 'assert_text', 'locator': {'by': 'testid', 'value': 'msg'}, 'expected': 'Bienvenido'}]


class Ports:
    def environment(self, environment_id):
        return {'name': 'Local', 'base_url': 'http://127.0.0.1:8765'}


def view(**fields):
    base = {'id': 'r1', 'kind': 'ui', 'name': 'Login UI', 'status': 'failed', 'started_at': 'a', 'finished_at': 'b',
            'environment_id': 'e', 'error': 'TimeoutError: Locator.click: Timeout 10000ms exceeded.', 'network_error': False,
            'http_status': None, 'duration_ms': None, 'request': None, 'response': None, 'enriched': [], 'assertions': [],
            'snapshot': {'name': 'Login UI', 'type': 'ui', 'steps': STEPS}, 'page': {'url': 'http://x/login', 'title': 'Login'},
            'steps': [{'index': 0, 'action': 'navigate', 'passed': True},
                      {'index': 1, 'action': 'click', 'passed': False, 'screenshot': 'r1-step1.png'}],
            'evidence': {'screenshot': 'r1.png', 'trace': 'r1-trace.zip'}}
    return {**base, **fields}


def test_a_failed_step_is_named_with_what_it_did_and_what_the_browser_said():
    failure = failure_report.build(view(), Ports())
    ui = failure['ui']
    assert failure['format'] == 'ltw.failure/1' and failure['kind'] == 'ui_step'
    assert failure['title'] == 'Login UI: paso 2 (clic en rol button «Ingresar») → falló'
    assert ui['failed_step']['number'] == 2 and ui['failed_step']['step']['locator'] == {
        'by': 'role', 'role': 'button', 'name': 'Ingresar'}                       # without the editor's empty fields
    assert [s['passed'] for s in ui['steps']] == [True, False] and [s['number'] for s in ui['not_run']] == [3]
    assert ui['evidence'] == {'screenshot': 'r1.png', 'trace': 'r1-trace.zip'} and ui['page']['title'] == 'Login'
    assert failure['diagnosis']['category'] == 'ui_element' and failure['request'] is None
    assert 'verificar el texto de testid «msg» = «Bienvenido»' in failure['fix_goal']
    brief = failure['brief_markdown']
    assert 'Fallo de prueba de navegador' in brief and '(no se ejecutó)' in brief and 'r1-trace.zip' in brief


def test_a_page_that_ended_on_a_login_is_hinted_only_when_the_test_did_not_go_there_on_purpose():
    elsewhere = view(page={'url': 'http://x/login', 'title': 'Acceso'},
                     snapshot={'steps': [{'action': 'navigate', 'url': '/panel'}] + STEPS[1:]})
    assert any('sesión' in hint for hint in failure_report.build(elsewhere, Ports())['diagnosis']['hints'])
    assert not any('sesión' in hint for hint in failure_report.build(view(), Ports())['diagnosis']['hints'])


def test_a_wrong_text_is_a_data_mismatch_and_a_missing_variable_is_a_setup_problem():
    wrong = view(error='AssertionError: Texto esperado «a» no encontrado en «b»',
                 steps=[{'index': 2, 'action': 'assert_text', 'passed': False}])
    assert failure_report.build(wrong, Ports())['diagnosis']['category'] == 'data_mismatch'
    unset = failure_report.build(view(error='ValueError: Variables sin resolver: user', steps=[]), Ports())
    assert unset['kind'] == 'unresolved_variable' and unset['diagnosis']['category'] == 'test_setup'
    assert unset['ui']['failed_step'] is None and len(unset['ui']['not_run']) == 3
