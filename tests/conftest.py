import contextlib
import os

import keyring
import keyring.backend
import pytest

from feid_quality.bootstrap.actors import AGENT
from feid_quality.bootstrap.installation import Installation

pytest_plugins = ['nicegui.testing.user_plugin']


class MemoryKeyring(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self):
        self.store = {}

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def get_password(self, service, username):
        return self.store.get((service, username))

    def delete_password(self, service, username):
        self.store.pop((service, username), None)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test has its own data folder and credential store."""
    folder = tmp_path / 'home'
    monkeypatch.setenv('FEID_QUALITY_HOME', str(folder))
    for name in [n for n in os.environ if n.startswith('LTW_')]:
        monkeypatch.delenv(name)
    previous = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())
    yield folder
    keyring.set_keyring(previous)


@pytest.fixture
def installation(home):
    current = Installation(home)
    yield current
    current.close()


@pytest.fixture
def call(installation):
    """call(capability, payload=None, pid=None, **fields), as the local user."""
    def invoke(capability, payload=None, pid=None, **fields):
        return installation.local(capability, {**(payload or {}), **fields}, project_id=pid)
    return invoke


@pytest.fixture
def agent(installation):
    return installation.as_(AGENT)


class Project:
    def __init__(self, call, name='Proyecto'):
        self._call = call
        self.id = call('projects.create', name=name)['id']

    def __call__(self, capability, payload=None, **fields):
        return self._call(capability, payload, self.id, **fields)

    def environment(self, url, name='api', **fields):
        return self('execution.environments.create', name=name, base_url=url, **fields)['environment']['id']

    def http(self, title, method, path, *assertions, environment=None, **technical):
        return self('materialization.implementations.create', title=title, environment_id=environment, steps=[{
            'kind': 'HTTP', 'technical': {'method': method, 'path': path, 'assertions': list(assertions), **technical}}])[
            'implementation']['id']

    def ui(self, title, *steps, environment, **settings):
        return self('materialization.implementations.create', title=title, environment_id=environment, settings=settings,
                    steps=[{'kind': 'UI', 'technical': s} for s in steps])['implementation']['id']

    def flow(self, title, *steps, environment, **fields):
        return self('materialization.workflows.create', title=title, environment_id=environment, steps=list(steps), **fields)[
            'workflow']['id']

    def run(self, implementation_id, **fields):
        """The record of a run of that test on its own."""
        done = self('execution.tests.run', implementation_id=implementation_id, **fields)
        return self('execution.records.get', record_id=done['execution_id'])

    def run_target(self, kind, target_id, **fields):
        """(its run, its executions in order), until it is done."""
        state = self('execution.runs.start', target_type=kind, target_id=target_id, **fields)
        while not state['done']:
            state = self('execution.runs.advance', run_id=state['run']['id'])
        found = self('execution.runs.get', run_id=state['run']['id'])
        return found['run'], sorted(found['executions'], key=lambda e: e['position'])


@pytest.fixture
def project(call):
    return Project(call)


@pytest.fixture
def new_project(call):
    return lambda name: Project(call, name)


@pytest.fixture
def sample_app():
    from sample_app.server import SampleApp
    with SampleApp() as app:
        yield app


@pytest.fixture
def second_app():
    """Another module, to cross from one to the other."""
    from sample_app.server import SampleApp
    with SampleApp() as app:
        yield app


@pytest.fixture
def chat_app():
    from sample_app.chat_server import ChatApp
    with ChatApp() as app:
        yield app


@pytest.fixture
def model(call):
    """A model of this machine, in use: its `server.replies` are what it answers next."""
    from sample_app.fake_llm import FakeLLM
    with FakeLLM() as fake:
        saved = call('governance.models.save', name='demo', provider='local', endpoint=fake.url + '/v1', model='modelo-demo')
        call('governance.models.activate', model_id=saved['model']['id'])
        yield fake


@pytest.fixture
def refused():
    """with refused('CODE') as why: …   — `why.value.message`."""
    from feid_quality.capabilities import CapabilityError

    @contextlib.contextmanager
    def check(code, text=''):
        with pytest.raises(CapabilityError) as info:
            yield info
        assert info.value.code.value == code and text.lower() in info.value.message.lower(), (info.value.code, info.value.message)
    return check
