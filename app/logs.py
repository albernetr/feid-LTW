"""Structured JSON-lines logging and a diagnostic bundle that never contains secrets."""
import json
import platform
import sys
import zipfile
from pathlib import Path
from feid_quality.platform.observability.json_log import JsonLinesLog, clean_log_line as _clean_line, redact as _clean
from . import core

# Moved to feid_quality.platform.observability (ADR-0004, M3); the v1 keeps its own logger name and file.
_log = JsonLinesLog(lambda: core.ROOT / 'logs', logger_name='local_test_workspace', file_name='workspace.log')


def log_dir():
    return _log.directory()


def event(name, **fields):
    """Writes one JSON line; sensitive keys and bearer tokens are redacted."""
    _log.event(name, **fields)


def diagnostic_package(destination):
    """ZIP with versions, record counts, sanitized environments and recent logs."""
    destination = Path(destination)
    info = {
        'created_at': core.now(), 'python': sys.version, 'platform': platform.platform(),
        'counts': {t: len(core.list_items(t)) for t in core.ALL_TABLES if t != 'settings'},
        'workspace_home': str(core.ROOT),
    }
    from importlib import metadata
    for package in ('nicegui', 'httpx', 'playwright', 'jsonschema', 'PyYAML', 'keyring'):
        try:
            info.setdefault('versions', {})[package] = metadata.version(package)
        except Exception:
            info.setdefault('versions', {})[package] = 'n/d'
    environments = [{'id': e['id'], 'name': e.get('name'), 'base_url': e.get('base_url'),
                     'auth_type': e.get('auth', {}).get('type')} for e in core.list_items('environments')]
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('info.json', json.dumps(info, indent=2, ensure_ascii=False))
        z.writestr('environments.json', json.dumps(environments, indent=2, ensure_ascii=False))
        for log_file in sorted(log_dir().glob('workspace.log*')):
            lines = log_file.read_text(encoding='utf-8', errors='replace').splitlines()[-2000:]
            z.writestr(f'logs/{log_file.name}', '\n'.join(json.dumps(_clean_line(line), ensure_ascii=False) for line in lines))
    return destination

