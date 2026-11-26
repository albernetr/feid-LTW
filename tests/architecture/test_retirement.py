"""Retirement test (ADR-0004, rule M5): everything under src/feid_quality imports
and works without the v1. It runs in a separate interpreter whose path holds
only src/, so `app`, `sample_app` and `scripts` cannot be found; any attempt to
import them fails the test. When this passes, the v1 folders can be deleted.
"""
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEGACY = ('app', 'sample_app', 'scripts')

PROBE = textwrap.dedent('''
    import importlib, pkgutil, sys
    sys.path[:] = [p for p in sys.path if p and not p.startswith({root!r})] + [{src!r}]
    legacy = {legacy!r}

    class BlockLegacy:
        def find_spec(self, name, path=None, target=None):
            if name.split('.')[0] in legacy:
                raise ImportError(f'feid_quality must not import the v1 package {{name!r}}')
            return None

    sys.meta_path.insert(0, BlockLegacy())
    import feid_quality
    failures = []
    for info in pkgutil.walk_packages(feid_quality.__path__, 'feid_quality.'):
        try:
            importlib.import_module(info.name)
        except Exception as exc:
            failures.append(f'{{info.name}}: {{exc!r}}')
    print('\\n'.join(failures))
    sys.exit(1 if failures else 0)
''')


def test_feid_quality_imports_without_the_v1(tmp_path):
    script = PROBE.format(root=str(ROOT), src=str(ROOT / 'src'), legacy=LEGACY)
    result = subprocess.run([sys.executable, '-c', script], cwd=tmp_path,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stdout + result.stderr
