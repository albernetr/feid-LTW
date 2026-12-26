"""WB-6: an OAuth 2.0 token is asked for once, reused until shortly before it expires, and renewed on demand."""
import datetime as dt

import pytest

from feid_quality.modules.execution.application.oauth2 import OAuth2Error, OAuth2Tokens
from feid_quality.shared_kernel.auth import clean_auth
from feid_quality.shared_kernel.errors import InvalidValue

AUTH = {'grant': 'client_credentials', 'token_url': 'https://auth/t', 'client_id': 'ltw', 'client_secret': 's'}


def test_a_token_is_reused_until_it_expires_and_renewed_when_asked():
    now, sent = [dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)], []

    def post(url, *, data, headers, timeout):
        sent.append(data)
        return 200, '', {'access_token': f't{len(sent)}', 'expires_in': 60}
    tokens = OAuth2Tokens(post, lambda: now[0])
    assert tokens.token(AUTH) == 't1' and tokens.token(AUTH) == 't1'
    now[0] += dt.timedelta(seconds=40)          # within the margin before it expires
    assert tokens.token(AUTH) == 't2'
    assert tokens.token(AUTH, fresh=True) == 't3'
    assert sent[0] == {'grant_type': 'client_credentials', 'client_id': 'ltw', 'client_secret': 's'}


def test_a_refused_token_says_why():
    tokens = OAuth2Tokens(lambda url, **kw: (401, '{"error":"invalid_client"}', {'error': 'invalid_client'}))
    with pytest.raises(OAuth2Error, match='401'):
        tokens.token(AUTH)


def test_an_authentication_keeps_only_what_its_kind_uses_and_never_a_value():
    assert clean_auth({'type': 'basic', 'username': ' qa ', 'secret': 'P', 'token_url': 'x'}, inheritable=True) == \
        {'type': 'basic', 'username': 'qa', 'secret': 'P'}
    assert clean_auth(None, inheritable=True) == {'type': 'inherit'}
    with pytest.raises(InvalidValue):
        clean_auth({'type': 'inherit'}, inheritable=False)
    with pytest.raises(InvalidValue, match='contraseña'):
        clean_auth({'type': 'oauth2', 'grant': 'password', 'token_url': 'https://a', 'client_id': 'c',
                    'username': 'u'}, inheritable=True)
