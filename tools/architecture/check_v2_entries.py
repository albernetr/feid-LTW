"""Which menu entries are really v2 (backlog-cierre-refactor.md, rule of 2026-11-29).

An entry is ready when ALL of this holds for its route:
  1. no file of the v1 (`app/`) registers the route or mentions it as a page;
  2. the module that serves it is registered from the v2 (`entrypoints/web/routes.py`);
  3. nothing that module loads, directly or not, inside `feid_quality`, is a host (`host.py`, `*_host.py`) —
     the modules through which a screen still calls the v1.

Run: python tools/architecture/check_v2_entries.py      (exit 1 when some entry is not ready)"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'src'
APP = ROOT / 'app'
ROUTES = SRC / 'feid_quality' / 'entrypoints' / 'web' / 'routes.py'

# The menu, in its order: (id, entry, route).
ENTRIES = [
    ('CR-1', 'Inicio', '/'), ('CR-2', 'Resumen', '/resumen'), ('CR-3', 'Banco de trabajo', '/workbench'),
    ('CR-4', 'Proyectos', '/projects'), ('CR-5', 'Módulos', '/module-groups'), ('CR-6', 'Componentes', '/modules'),
    ('CR-7', 'Ambientes', '/environments'), ('CR-8', 'Historias de usuario', '/stories'),
    ('CR-9', 'Casos de prueba', '/test-specs'), ('CR-10', 'Diseñador de plantillas', '/report-designer'),
    ('CR-11', 'Casos API', '/cases'), ('CR-11', 'Casos UI', '/ui-cases'), ('CR-12', 'Funcionalidades', '/features'),
    ('CR-13', 'Flujos', '/suites'), ('CR-14', 'Suites', '/suite-groups'), ('CR-15', 'Conversaciones', '/chat'),
    ('CR-16', 'Observador', '/observer'), ('CR-17', 'Programaciones', '/schedules'),
    ('CR-18', 'Variables y secuencias', '/sequences'), ('CR-19', 'Conjuntos de datos', '/datasets'),
    ('CR-20', 'Integraciones', '/integrations'), ('CR-21', 'Historial', '/runs'), ('CR-22', 'Defectos', '/defects'),
    ('CR-23', 'Importar / Exportar', '/portable'), ('CR-24', 'Reportes', '/reports/user-story'),
    ('CR-25', 'Modelos de IA', '/models'), ('CR-26', 'Base de datos', '/storage'), ('CR-27', 'Usuarios', '/users'),
]


def module_file(name: str) -> Path | None:
    base = SRC.joinpath(*name.split('.'))
    for candidate in (base.with_suffix('.py'), base / '__init__.py'):
        if candidate.is_file():
            return candidate
    return None


def module_name(path: Path) -> str:
    parts = path.relative_to(SRC).with_suffix('').parts
    return '.'.join(parts[:-1] if parts[-1] == '__init__' else parts)


def imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    package = module_name(path) if path.name == '__init__.py' else module_name(path).rsplit('.', 1)[0]
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split('.')
                base = base[:len(base) - node.level + 1]
                prefix = '.'.join(base + ([node.module] if node.module else []))
            else:
                prefix = node.module or ''
            found.add(prefix)
            found |= {f'{prefix}.{a.name}' for a in node.names}
    return {n for n in found if n.startswith('feid_quality') and module_file(n)}


def reachable(start: str) -> set[str]:
    seen, pending = set(), [start]
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        path = module_file(name)
        if path is not None and '.entrypoints.' in name:   # modules and platform never reach a host
            pending.extend(imports_of(path) - seen)
    return seen


def v2_registered() -> dict[str, str]:
    """route -> module registered from routes.py (its ROUTE/LIST_ROUTE constants or protected_page calls)."""
    routes = {}
    for name in imports_of(ROUTES):
        path = module_file(name)
        if path is None or name.endswith('.web'):
            continue
        for route in re.findall(r"""(?:ROUTE\w*\s*=\s*|protected_page\()['"]([^'"]+)['"]""", path.read_text(encoding='utf-8')):
            routes[route] = name
        for pair in re.findall(r"""ROUTE\w*,\s*\w+\s*=\s*['"]([^'"]+)['"],\s*['"]([^'"]+)['"]""", path.read_text(encoding='utf-8')):
            routes.update({r: name for r in pair})
    return routes


def v1_registrations(route: str) -> list[str]:
    """v1 files that register the route: `protected_page('<route>')`, or `protected_page(<x>.ROUTE)` over a v2
    screen whose ROUTE is that route."""
    literal = re.compile(r"""protected_page\(\s*['"]%s['"]""" % re.escape(route))
    found = []
    for path in APP.rglob('*.py'):
        text = path.read_text(encoding='utf-8')
        if literal.search(text):
            found.append(str(path.relative_to(ROOT)))
            continue
        for alias in re.findall(r'protected_page\(\s*(\w+)\.ROUTE\s*\)', text):
            source = re.search(r'from (feid_quality[\w.]*) import [^\n]*\b%s\b' % alias, text)
            module = source and module_file(f'{source.group(1)}.{alias}')
            if module and re.search(r"""^ROUTE\s*=\s*['"]%s['"]""" % re.escape(route), module.read_text(encoding='utf-8'), re.M):
                found.append(str(path.relative_to(ROOT)))
    return found


def main() -> int:
    registered = v2_registered()
    ready = 0
    for cr, entry, route in ENTRIES:
        problems = []
        v1 = v1_registrations(route)
        if v1:
            problems.append('la v1 registra la ruta: ' + ', '.join(v1))
        module = registered.get(route)
        if module is None:
            problems.append('no se registra desde la v2 (routes.py)')
        else:
            hosts = sorted(m for m in reachable(module) if m.rsplit('.', 1)[-1].endswith('host'))
            if hosts:
                problems.append('carga anfitriones: ' + ', '.join(hosts))
        ready += not problems
        print(f'{"LISTO  " if not problems else "PARCIAL"} {cr:6} {entry:26} {route:20} {"; ".join(problems)}')
    print(f'\n{ready} de {len(ENTRIES)} entradas listas')
    return 0 if ready == len(ENTRIES) else 1


if __name__ == '__main__':
    sys.exit(main())
