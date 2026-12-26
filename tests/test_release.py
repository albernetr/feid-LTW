"""What is handed out: a package without data, caches or credentials, and a manual that matches the product."""
import re
import zipfile

import pytest

from feid_quality.modules.materialization.api import ASSERTION_TYPES, STEP_ACTIONS
from scripts import build_manual, make_release

ROOT = make_release.ROOT
MANUAL = '\n'.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'docs' / 'manual' / 'src').glob('*.md')))
NEVER = ('__pycache__', '.pytest_cache', 'evidence/', '.sqlite3', '.pyc', '.venv', '.lock', '.env', 'dist/', '/data/')


def test_the_package_has_the_product_and_no_data():
    target = make_release.main('test')
    try:
        with zipfile.ZipFile(target) as z:
            names = z.namelist()
        assert any(n.endswith('/run.py') for n in names) and any(n.endswith('feid_quality/bootstrap/main.py') for n in names)
        assert [n for n in names if any(t in n for t in NEVER) and 'feid_quality/' not in n] == []
    finally:
        target.unlink(missing_ok=True)


def test_the_images_and_links_of_the_manual_exist():
    used = set(re.findall(r'\]\(img/([^)]+)\)', MANUAL))
    there = {p.name for p in (ROOT / 'docs' / 'manual' / 'img').glob('*.png')}
    assert used == there
    body, _ = build_manual.prepare(MANUAL)
    anchors = set(re.findall(r'<a id="([^"]+)"></a>', body))
    assert [t for t in re.findall(r'\]\(#([^)]+)\)', body) if t not in anchors] == []


@pytest.mark.parametrize('kind', sorted(ASSERTION_TYPES))
def test_every_assertion_is_in_the_manual(kind):
    assert f'`{kind}`' in MANUAL


def test_the_manual_names_the_actions_and_no_personal_path():
    for spec in STEP_ACTIONS.values():
        assert spec['label'].split(' ')[0] in MANUAL
    for text in ('FEID_QUALITY_HOME', 'LTW_PORT', 'LTW_AGENT_TOKEN', 'LTW_BACKEND', '--only-failed', '--status-report'):
        assert text in MANUAL, text
    assert 'niu81' not in MANUAL and 'AppData' not in MANUAL.replace('%LOCALAPPDATA%', '')
    assert 'TEST_WORKSPACE_HOME' not in MANUAL
