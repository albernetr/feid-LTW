"""Generate the import-linter contracts that enforce the dependency rules of
docs/architecture/source-structure.md (R1-R8, W2-W3) and ADR-0004 (M1).

The contracts are derived from the packages that actually exist under
src/feid_quality, so adding a module only requires re-running this script:

    python tools/architecture/generate_import_contracts.py --write

Without --write it prints the generated block. tests/architecture checks that
pyproject.toml is in sync with this generator.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = 'feid_quality'
SRC = ROOT / 'src' / PACKAGE
PYPROJECT = ROOT / 'pyproject.toml'
BEGIN = '# >>> generated import-linter contracts (tools/architecture/generate_import_contracts.py)'
END = '# <<< generated import-linter contracts'
# What lives beside the product and it never imports (M1).
BESIDE = ['sample_app', 'scripts']
LAYERS = ['domain', 'application', 'infrastructure']
# Third-party frameworks the domain must never import (R1: pure Python, no I/O, no frameworks).
DOMAIN_FORBIDDEN_EXTERNAL = ['nicegui', 'fastapi', 'starlette', 'uvicorn', 'sqlalchemy', 'alembic', 'httpx',
                             'playwright', 'keyring', 'pydantic', 'pytds', 'docx', 'yaml']


def _subpackages(path: Path) -> list[str]:
    return sorted(p.name for p in path.iterdir() if p.is_dir() and (p / '__init__.py').exists())


def modules() -> list[str]:
    return _subpackages(SRC / 'modules')


def web_contexts() -> list[str]:
    reserved = {'shell', 'design_system', 'shared'}
    return [name for name in _subpackages(SRC / 'entrypoints' / 'web') if name not in reserved]


def _list(items: list[str], indent: str = '    ') -> str:
    return '[\n' + ''.join(f'{indent}"{item}",\n' for item in items) + ']'


def _contract(name: str, kind: str, **fields) -> str:
    lines = ['[[tool.importlinter.contracts]]', f'name = "{name}"', f'type = "{kind}"']
    for key, value in fields.items():
        lines.append(f'{key} = {_list(value) if isinstance(value, list) else value}')
    return '\n'.join(lines)


def contracts() -> list[str]:
    # R2 and R4 are about DIRECT imports: going through a facade (`<module>.api`) or through `capabilities` is
    # the allowed path, even though that facade imports its own internals. Every other contract also forbids
    # indirect chains.
    pkg = PACKAGE
    mods = modules()
    out: list[str] = []

    out.append(_contract('M1 - the product stands on its own', 'forbidden',
                         source_modules=[pkg], forbidden_modules=BESIDE))

    out.append(_contract('R1/R3 - layers inside every module', 'layers',
                         containers=[f'{pkg}.modules.{m}' for m in mods],
                         layers=['api', 'infrastructure', 'application', 'domain']))

    for m in mods:
        others = [o for o in mods if o != m]
        out.append(_contract(f'R1 - domain of {m} is pure', 'forbidden',
                             source_modules=[f'{pkg}.modules.{m}.domain'],
                             forbidden_modules=[f'{pkg}.modules.{o}' for o in others] + [
                                 f'{pkg}.capabilities', f'{pkg}.entrypoints', f'{pkg}.platform', f'{pkg}.bootstrap'] + DOMAIN_FORBIDDEN_EXTERNAL))
        private = [f'{pkg}.modules.{o}.{layer}' for o in others for layer in LAYERS]
        out.append(_contract(f'R2 - {m} only uses other modules through their api', 'forbidden',
                             source_modules=[f'{pkg}.modules.{m}'], forbidden_modules=private,
                             allow_indirect_imports='true'))

    out.append(_contract('R4 - entry points only call capabilities', 'forbidden',
                         source_modules=[f'{pkg}.entrypoints'],
                         forbidden_modules=[f'{pkg}.modules', f'{pkg}.bootstrap'],
                         allow_indirect_imports='true'))
    out.append(_contract('R4 - capabilities only use module facades', 'forbidden',
                         source_modules=[f'{pkg}.capabilities'],
                         forbidden_modules=[f'{pkg}.modules.{m}.{layer}' for m in mods for layer in LAYERS] + [
                             f'{pkg}.entrypoints', f'{pkg}.bootstrap'],
                         allow_indirect_imports='true'))
    out.append(_contract('R6 - no module depends on traceability', 'forbidden',
                         source_modules=[f'{pkg}.modules.{m}' for m in mods if m != 'traceability'],
                         forbidden_modules=[f'{pkg}.modules.traceability']))
    out.append(_contract('R7 - platform knows no module', 'forbidden',
                         source_modules=[f'{pkg}.platform'],
                         forbidden_modules=[f'{pkg}.modules', f'{pkg}.capabilities', f'{pkg}.entrypoints', f'{pkg}.bootstrap']))
    out.append(_contract('R8 - only bootstrap knows everything', 'forbidden',
                         source_modules=[f'{pkg}.shared_kernel', f'{pkg}.modules', f'{pkg}.capabilities',
                                         f'{pkg}.entrypoints', f'{pkg}.platform'],
                         forbidden_modules=[f'{pkg}.bootstrap']))
    out.append(_contract('Shared kernel depends on nothing else', 'forbidden',
                         source_modules=[f'{pkg}.shared_kernel'],
                         forbidden_modules=[f'{pkg}.modules', f'{pkg}.capabilities', f'{pkg}.entrypoints', f'{pkg}.platform']))
    out.append(_contract('W2 - design system has no business knowledge', 'forbidden',
                         source_modules=[f'{pkg}.entrypoints.web.design_system'],
                         forbidden_modules=[f'{pkg}.capabilities', f'{pkg}.entrypoints.web.shared'] + [
                             f'{pkg}.entrypoints.web.{c}' for c in web_contexts()]))
    out.append(_contract('W3 - screens never import other screens', 'independence',
                         modules=[f'{pkg}.entrypoints.web.{c}' for c in web_contexts()]))
    return out


def generated_block() -> str:
    header = '\n'.join([
        BEGIN,
        '[tool.importlinter]',
        f'root_packages = {_list([PACKAGE] + BESIDE)}',
        'include_external_packages = true',
        '',
    ])
    return header + '\n' + '\n\n'.join(contracts()) + '\n' + END + '\n'


def current_block(text: str) -> str | None:
    match = re.search(re.escape(BEGIN) + r'.*?' + re.escape(END) + r'\n', text, flags=re.S)
    return match.group(0) if match else None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--write', action='store_true', help='update pyproject.toml in place')
    args = parser.parse_args(argv)
    block = generated_block()
    if not args.write:
        print(block)
        return 0
    text = PYPROJECT.read_text(encoding='utf-8')
    existing = current_block(text)
    text = text.replace(existing, block) if existing else text.rstrip('\n') + '\n\n' + block
    PYPROJECT.write_text(text, encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
