"""E1: pieces moved to feid_quality.platform keep the v1 behaviour."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src'))
from feid_quality.platform.config import data_dir  # noqa: E402
from feid_quality.platform.llm import transport  # noqa: E402
from feid_quality.platform.observability.json_log import JsonLinesLog, redact  # noqa: E402


def test_data_dir_override_portable_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv('X_HOME', str(tmp_path / 'override'))
    assert data_dir.resolve_data_dir(override_env='X_HOME', portable_dir=tmp_path / 'data', fallback=tmp_path / 'fb') \
        == tmp_path / 'override'
    monkeypatch.delenv('X_HOME')
    assert data_dir.resolve_data_dir(override_env='X_HOME', portable_dir=tmp_path / 'data', fallback=tmp_path / 'fb') \
        == tmp_path / 'data'
    assert data_dir.resolve_data_dir(portable_dir=tmp_path / 'missing' / 'data', fallback=tmp_path / 'fb') \
        == tmp_path / 'fb'


def test_feid_quality_data_never_lives_in_the_source_tree(monkeypatch):
    monkeypatch.delenv(data_dir.HOME_ENV, raising=False)
    monkeypatch.delenv(data_dir.PORTABLE_ENV, raising=False)
    source_tree = Path(__file__).resolve().parents[3]
    assert source_tree not in data_dir.feid_quality_data_dir().parents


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


def test_the_new_database_follows_the_v1_folder_and_never_uses_wal_on_a_network_share(tmp_path):
    from feid_quality.platform.persistence.location import UnsupportedBackend, database_url, journal_mode
    assert database_url(tmp_path).endswith(f'{tmp_path.as_posix()}/feid_quality.sqlite3')
    assert journal_mode(r'\\servidor\equipo\workspace.sqlite3') == 'DELETE'
    with pytest.raises(UnsupportedBackend):
        database_url(tmp_path, 'azure_sql')   # until the Q-020 spike


def test_storage_config_keeps_passwords_out_of_its_file_and_seals_exports(tmp_path):
    from feid_quality.platform.persistence.storage_config import StorageConfig
    vault = {}
    config = StorageConfig(lambda: tmp_path, read_secret=vault.get, write_secret=vault.__setitem__,
                           backend_env='FQ_TEST_BACKEND', export_format='test/1')
    config.set_azure_sql('srv', 'db', 'user', 'pw')
    assert 'pw' not in (tmp_path / 'storage_config.json').read_text(encoding='utf-8')
    sealed = config.export_sealed('frase')
    vault.clear()
    assert config.import_sealed(sealed, 'frase')['server'] == 'srv' and vault['azure_sql_password'] == 'pw'
    assert config.active_backend() == 'sqlite'   # importing never activates
