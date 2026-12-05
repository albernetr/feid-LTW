"""What every installation stands on: where its data is, its log, its models and its storage settings."""
import json

from feid_quality.platform.config import data_dir
from feid_quality.platform.llm import transport
from feid_quality.platform.observability.json_log import JsonLinesLog, redact


def test_the_data_folder_is_the_given_one_else_the_one_next_to_the_program(tmp_path, monkeypatch):
    monkeypatch.setattr(data_dir, 'program_dir', lambda: tmp_path)
    monkeypatch.setattr(data_dir, 'user_data_dir', lambda: tmp_path / 'user')
    monkeypatch.delenv(data_dir.HOME_ENV, raising=False)
    assert data_dir.feid_quality_data_dir() == tmp_path / 'data'          # not there yet: it will be made
    (tmp_path / 'data').mkdir()
    assert data_dir.feid_quality_data_dir() == tmp_path / 'data'
    monkeypatch.setattr(data_dir.os, 'access', lambda path, mode: False)  # read-only install folder
    assert data_dir.feid_quality_data_dir() == tmp_path / 'user'
    monkeypatch.setenv(data_dir.HOME_ENV, str(tmp_path / 'given'))
    assert data_dir.feid_quality_data_dir() == tmp_path / 'given'


def test_log_redacts_secrets(tmp_path):
    log = JsonLinesLog(lambda: tmp_path, logger_name='test_feid_quality', file_name='t.log')
    log.event('call', password='hunter2', note='Authorization: Bearer abc.def')
    record = json.loads((tmp_path / 't.log').read_text(encoding='utf-8').splitlines()[-1])
    assert record['password'] == '[REDACTED]' and 'abc.def' not in record['note']
    assert redact({'api_key': 'x'}) == {'api_key': '[REDACTED]'}


def test_model_transport_builds_both_protocols():
    foundry = transport.ModelEndpoint('openai', 'https://r.openai.azure.com/openai/v1', 'gpt', 'api-key')
    claude = transport.ModelEndpoint('anthropic', 'https://api.anthropic.com', 'claude', 'x-api-key')
    assert transport.endpoint_url(foundry).endswith('/chat/completions')
    assert transport.endpoint_url(claude) == 'https://api.anthropic.com/v1/messages'
    assert transport.request_headers(foundry, 'k')['api-key'] == 'k'
    assert transport.request_payload(claude, 's', 'u', 10)['system'] == 's'
    assert transport.is_local('http://127.0.0.1:11434/v1') and not transport.is_local(foundry.base_url)


def test_a_database_on_a_network_share_never_uses_wal(tmp_path):
    from feid_quality.platform.persistence.location import journal_mode, local_url
    assert str(local_url(tmp_path)).endswith('feid_quality.sqlite3')
    assert journal_mode(r'\\servidor\equipo\workspace.sqlite3') == 'DELETE'


def test_the_backend_is_the_saved_one_unless_the_environment_fixes_it(tmp_path, monkeypatch):
    from feid_quality.platform.persistence.storage_config import AZURE_SQL, SQLITE, StorageConfig
    config = StorageConfig(lambda: tmp_path, {}.get)
    assert config.active_backend() == SQLITE and config.missing()
    monkeypatch.setenv('LTW_BACKEND', AZURE_SQL)
    assert config.active_backend() == AZURE_SQL
