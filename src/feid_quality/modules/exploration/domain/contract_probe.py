"""The automatic exploration of a component's contract (CR-6): what is safe to call, with what, and what to check —
all read from the contract, not guessed. Which operations exist, which are reads (GET) and which are writes, which
path parameters can be filled from another operation's listing, and where an identifier such as `id` sits in a
response (maybe behind a wrapper key) are things the contract already states. Writes are listed, never called.

It replaces the repetitive part of exploring a service by hand: open the contract, find a safe GET, guess where the
id lives, call it, notice the extraction path is wrong because the response wraps the object, fix it, go on to the
next one and, at the end, write up what matched, what did not and why. Pure: the schemas, the values found in the
listings and the outcome of each call come in; whoever calls the service is the application."""
from __future__ import annotations

import copy
import re

ID_NAME_RE = re.compile(r'(^id$|^uuid$|_id$|Id$|ID$)')
GENERATED_TAG = 'auto-explorado'
MAX_LISTING_SAMPLES = 40
MAX_SELF_HEAL_ATTEMPTS = 3
WRITES = ('POST', 'PUT', 'PATCH', 'DELETE')
TIMEOUT = 20


# --------------------------------------------------------------------------- reading the contract

def _unwrap(schema):
    """Pydantic-style optional fields show up as anyOf: [{type}, {type: null}]; look past that wrapper."""
    if isinstance(schema, dict) and isinstance(schema.get('anyOf'), list):
        for option in schema['anyOf']:
            if isinstance(option, dict) and option.get('type') != 'null':
                return option
    return schema if isinstance(schema, dict) else {}


def id_paths(schema) -> list[str]:
    """Where a scalar identifier sits in a response, shallowest and declared first: ['$.id', '$.process.id', …].
    The match is on the property name (id, dataset_id, …)."""
    found = []

    def recurse(node, path, depth):
        if depth > 4 or not isinstance(node, dict):
            return
        node = _unwrap(node)
        for name, sub in (node.get('properties') or {}).items():
            sub_u = _unwrap(sub)
            if ID_NAME_RE.search(name) and sub_u.get('type') in ('string', 'integer'):
                found.append(f'{path}.{name}')
            if sub_u.get('type') == 'object':
                recurse(sub_u, f'{path}.{name}', depth + 1)
    recurse(schema, '$', 0)
    return found


def listing_paths(schema) -> list[str]:
    """Where a list of objects with an id lives in a response: ['$.items[0].id', '$.data.datasets[0].id', …]."""
    found = []

    def recurse(node, path, depth):
        if depth > 4 or not isinstance(node, dict):
            return
        node = _unwrap(node)
        if node.get('type') == 'array':
            items = _unwrap(node.get('items') or {})
            ids = id_paths(items) if items.get('type') == 'object' else (
                ['$'] if items.get('type') in ('string', 'integer') else [])
            if ids:
                found.append(path + '[0]' + ids[0][1:])
            return
        for name, sub in (node.get('properties') or {}).items():
            recurse(_unwrap(sub), f'{path}.{name}', depth + 1)
    recurse(schema, '$', 0)
    return found


def every_item(listing_path: str) -> str:
    """'$.items[0].id' -> '$.items[*].id': the same path over the whole list."""
    return re.sub(r'\[0\]', '[*]', listing_path)


def success_status(operation) -> int:
    """The first 2xx the contract documents for this operation, or a sane default by method."""
    for code in sorted((operation.get('responses') or {}), key=lambda c: (not c.startswith('2'), c)):
        if code.startswith('2'):
            return int(code) if code.isdigit() else ({'POST': 201}.get(operation['method'], 200))
    return {'POST': 201, 'DELETE': 204}.get(operation['method'], 200)


def path_params(operation) -> list[str]:
    return re.findall(r'\{(\w+)\}', operation['path'])


def required_query_params(operation) -> list[str]:
    return [p['name'] for p in operation.get('parameters', [])
            if isinstance(p, dict) and p.get('in') == 'query' and p.get('required')]


def operation_key(operation) -> str:
    return f'{operation["method"]} {operation["path"]}'


# --------------------------------------------------------------------------- the plan

def harvest_sources(operations) -> list[dict]:
    """The GETs with no parameter to fill: each is ready to probe, and the listings among them are called first to
    harvest real identifiers for the others."""
    return [o for o in operations if o['method'] == 'GET' and not path_params(o) and not required_query_params(o)]


def pool_keys(path: str) -> set[str]:
    """The names a listing's values may answer to: its last path segment names the resource (/datasets ->
    datasets, dataset, datasets_id, dataset_id)."""
    base = path.rstrip('/').rsplit('/', 1)[-1]
    return {base, base.rstrip('s'), base + '_id', base.rstrip('s') + '_id'}


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a.strip('/').split('/'), b.strip('/').split('/')):
        if x != y:
            break
        n += 1
    return n


def resolve(operation, pool: dict, sources: dict) -> tuple[str, list[str]]:
    """The operation's path with each parameter filled from the pool, and the parameters nothing could fill."""
    path, missing = operation['path'], []
    for param in path_params(operation):
        bare = re.sub(r'_?[Ii]d$', '', param)
        value = next((pool[c][0] for c in (param, param.lower(), bare, bare.lower()) if pool.get(c)), None)
        if value is None:   # prefix matching against the operation's own path (org_id ~ /organizations)
            best = max((k for k in pool if pool[k]), key=lambda k: _common_prefix(operation['path'], sources.get(k, '')),
                       default=None)
            if best and _common_prefix(operation['path'], sources.get(best, '')) >= 1:
                value = pool[best][0]
        if value is None:
            missing.append(param)
        else:
            path = path.replace('{' + param + '}', value)
    return path, missing


def plan(operations, listings: dict, pool: dict, sources: dict) -> dict:
    """{ready: [{operation, resolved_path, kind, listing_paths}], blocked: [{operation, reason}], writes: [...]}.
    `listings`: {operation key: its listing paths}, for the parameterless GETs."""
    gets = [o for o in operations if o['method'] == 'GET']
    ready, blocked = [], []
    for op in harvest_sources(operations):
        found = listings.get(operation_key(op)) or []
        ready.append({'operation': op, 'resolved_path': op['path'], 'kind': 'listing' if found else 'leaf',
                      'listing_paths': found})
    for op in (o for o in gets if path_params(o)):
        path, missing = resolve(op, pool, sources)
        if missing or required_query_params(op):
            blocked.append({'operation': op, 'reason': f"faltan valores para: {', '.join(missing + required_query_params(op))}"})
        else:
            ready.append({'operation': op, 'resolved_path': path, 'kind': 'leaf', 'listing_paths': []})
    return {'ready': ready, 'blocked': blocked, 'writes': [o for o in operations if o['method'] in WRITES]}


# --------------------------------------------------------------------------- a test from the contract alone

def build_case(entry, schema, component_id, component_name='', headers=None) -> dict:
    """The test of one ready operation: its status and schema as the contract declares them, and the first place
    an identifier may sit as its extraction (the other candidates are kept to heal a wrong guess)."""
    op = entry['operation']
    ids = id_paths(schema) if schema else []
    assertions = [{'type': 'status', 'expected': success_status(op)}]
    if schema:
        assertions.append({'type': 'json_schema', 'schema': schema})
    return {'name': f'[{GENERATED_TAG}] {operation_key(op)}', 'method': op['method'], 'path': entry['resolved_path'],
            'headers': dict(headers or {}), 'query': {}, 'body': None, 'variables': {}, 'timeout': TIMEOUT,
            'assertions': assertions, 'extract': [{'name': 'id', 'source': 'json', 'path': ids[0]}] if ids else [],
            'tags': [GENERATED_TAG] + [t for t in op.get('tags', []) if t != GENERATED_TAG],
            'notes': op.get('summary', ''),
            'explorer': {'module_id': component_id, 'operation': operation_key(op), 'id_paths': ids, 'id_path_attempt': 0}}


def healed(case, outcome, operation) -> dict | None:
    """When every failed rule is the schema one and the status is the declared one, the guess of where the id sits
    may be wrong: the case with the next candidate — the `$.id` vs `$.process.id` mistake, fixed from the contract,
    not by poking at the live response until something sticks."""
    candidates = case.get('explorer', {}).get('id_paths') or []
    attempt = case.get('explorer', {}).get('id_path_attempt', 0) + 1
    if attempt >= len(candidates) or attempt > MAX_SELF_HEAL_ATTEMPTS:
        return None
    failing = {a['rule']['type'] for a in outcome.get('assertions', []) if not a['passed']}
    if not failing <= {'json_schema'} or outcome.get('http_status') != success_status(operation):
        return None
    fixed = copy.deepcopy(case)
    fixed['extract'] = [{'name': 'id', 'source': 'json', 'path': candidates[attempt]}]
    fixed['explorer']['id_path_attempt'] = attempt
    return fixed


# --------------------------------------------------------------------------- the write-up

def report(component_name: str, operation_count: int, project_name: str, results: list[dict], blocked: list[dict]) -> str:
    """Markdown of one exploration: coverage, what needs a person and why. `results`: [{operation, classification,
    http_status, error}]; `blocked`: [{operation, reason}]."""
    review = [r for r in results if r['classification'] != 'passed']
    lines = [f'# Exploración automática: {component_name}', '',
             f'**Proyecto:** {project_name} · **Operaciones del contrato:** {operation_count}', '',
             '## Cobertura', '', f'- {len(results)} lectura(s) sin parámetros bloqueantes, ejecutadas',
             f'- {len(results) - len(review)} coinciden con lo que declara el contrato',
             f'- {len(review)} necesitan revisión (el contrato y la respuesta real no coinciden)',
             f'- {len(blocked)} no se pudieron ejecutar (sin datos para resolver sus parámetros)', '']
    if review:
        lines += ['## Necesitan revisión', '']
        for r in review:
            lines.append(f'- **{operation_key(r["operation"])}** ({r["classification"]}): HTTP {r.get("http_status")}'
                         + (f' — {r.get("error")}' if r.get('error') else ''))
        lines.append('')
    if blocked:
        lines += ['## Sin ejecutar (faltan datos)', ''] + [
            f'- {operation_key(b["operation"])}: {b["reason"]}' for b in blocked] + ['']
    return '\n'.join(lines)
