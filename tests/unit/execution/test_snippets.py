"""WB-12: every language renders every kind of body and authentication, and no secret value is ever written."""
import itertools

import pytest

from feid_quality.modules.execution.application import snippets

BODIES = {
    'json': {'body_mode': 'json', 'body': {'n': '{{nombre}}'}},
    'form': {'body_mode': 'form', 'body': {'a': '1', 'b': '{{secret:FORM_KEY}}'}},
    'multipart': {'body_mode': 'multipart', 'body': [{'name': 'f', 'attachment_id': 'x', 'filename': 'a.txt'},
                                                      {'name': 'n', 'value': 'v'}]},
    'graphql': {'body_mode': 'graphql', 'body': {'query': '{ yo }', 'variables': {}}},
    'xml': {'body_mode': 'xml', 'body': '<a/>'},
    'none': {'body_mode': 'none', 'body': None},
}
AUTHS = [{'type': 'none'}, {'type': 'bearer', 'secret': 'TOK'}, {'type': 'basic', 'username': 'qa', 'secret': 'PW'},
         {'type': 'api_key', 'secret': 'KEY', 'in': 'query', 'header': 'api_key'},
         {'type': 'oauth2', 'token_url': 'https://auth/t', 'client_id': 'c'}]


@pytest.mark.parametrize('language, body, auth', list(itertools.product(snippets.LANGUAGES, BODIES, range(len(AUTHS)))))
def test_every_language_renders_every_body_and_authentication(language, body, auth):
    technical = {'method': 'POST', 'path': '/x/:id', 'path_params': {'id': '7'}, 'query': {'q': 'a b'},
                 'headers': {'X-Uno': '1'}, 'timeout': 20, **BODIES[body]}
    code = snippets.render(snippets.prepare(technical, 'https://api.example', AUTHS[auth], {'nombre': 'Ana'}), language)
    assert 'https://api.example/x/7' in code
    if AUTHS[auth].get('secret'):
        assert AUTHS[auth]['secret'] in code and 'Secretos' in code


def test_a_known_variable_is_replaced_and_an_unknown_one_stays():
    snippet = snippets.prepare({'method': 'GET', 'path': '/{{a}}/{{b}}', 'timeout': 20}, 'https://h', {}, {'a': 'uno'})
    assert snippets.render(snippet, 'python').count('https://h/uno/{{b}}') == 1
