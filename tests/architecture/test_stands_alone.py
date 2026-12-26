"""The product stands on its own: everything under src/feid_quality imports with only src/ on the path, so neither the
samples, the scripts nor the tests can be found."""
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BESIDE = ('sample_app', 'scripts', 'tests')

PROBE = textwrap.dedent('''
    import importlib, pkgutil, sys
    sys.path[:] = [p for p in sys.path if p and not p.startswith({root!r})] + [{src!r}]
    beside = {beside!r}

    class BlockBeside:
        def find_spec(self, name, path=None, target=None):
            if name.split('.')[0] in beside:
                raise ImportError(f'feid_quality must not import {{name!r}}')
            return None

    sys.meta_path.insert(0, BlockBeside())
    import feid_quality
    failures = []
    for info in pkgutil.walk_packages(feid_quality.__path__, 'feid_quality.'):
        if info.name.endswith('__main__'):
            continue
        try:
            importlib.import_module(info.name)
        except Exception as exc:
            failures.append(f'{{info.name}}: {{exc!r}}')
    print('\\n'.join(failures))
    sys.exit(1 if failures else 0)
''')


def test_feid_quality_imports_on_its_own(tmp_path):
    script = PROBE.format(root=str(ROOT), src=str(ROOT / 'src'), beside=BESIDE)
    result = subprocess.run([sys.executable, '-c', script], cwd=tmp_path,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stdout + result.stderr
