"""Applying enrichment rules to a request just before it is sent: data from earlier steps of a flow (`step`,
`template` with `{{@alias:$.path}}`), variables or fixed values. The rules belong to the flow (`materialization`);
here they only act on one request."""
from __future__ import annotations

import copy
import json
import re

from .json_paths import PathError, extract_path, remove_path, set_path
from .variables import substitute

__all__ = ['EnrichmentError', 'STEP_REF', 'resolve_source', 'describe_enrichment', 'apply_enrichment']

STEP_REF = re.compile(r'\{\{@([A-Za-z_][\w-]*):([^}]*)\}\}')


class EnrichmentError(ValueError):
    pass


def resolve_source(source: dict, context: dict, variables: dict, resolve_secret=None, secrets_used=None):
    """The value a rule's source points to. `context` maps a step alias to {http_status, headers, body}; a
    template may also use {{name}} and {{secret:NAME}}."""
    kind = source.get('type')
    if kind == 'literal':
        return copy.deepcopy(source.get('value'))
    if kind == 'var':
        name = source.get('name', '')
        if name not in variables:
            raise EnrichmentError(f'la variable «{name}» no está definida')
        return variables[name]
    if kind == 'step':
        alias, path = source.get('step', ''), (source.get('path') or '').strip()
        step = context.get(alias)
        if step is None:
            raise EnrichmentError(f'el paso «{alias}» aún no se ejecutó o no devolvió respuesta')
        if path in ('', '$'):
            return copy.deepcopy(step['body'])
        try:
            return copy.deepcopy(extract_path(step['body'], path))
        except PathError:
            raise EnrichmentError(f'«{path}» no existe en la respuesta del paso «{alias}»')
    if kind == 'template':
        def inject(match):
            value = resolve_source({'type': 'step', 'step': match.group(1), 'path': match.group(2)}, context, variables)
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return substitute(STEP_REF.sub(inject, str(source.get('value', ''))), variables, secrets_used, resolve_secret)
    raise EnrichmentError(f'origen no soportado «{kind}»')


def _as_text(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def describe_enrichment(op: dict) -> str:
    source = op.get('source') or {}
    kind = source.get('type')
    origin = {'literal': lambda: json.dumps(source.get('value'), ensure_ascii=False)[:40],
              'step': lambda: f'paso {source.get("step")} {source.get("path") or "(respuesta completa)"}',
              'var': lambda: f'variable {source.get("name")}',
              'template': lambda: f'texto «{str(source.get("value", ""))[:40]}»'}.get(kind, lambda: '?')()
    where = {'body': 'body', 'headers': 'header', 'query': 'query', 'path': 'ruta'}.get(op.get('target'), '?')
    key = op.get('path') or ''
    if op.get('action') == 'remove':
        return f'Quitar {where} {key}'.strip()
    verb = 'Combinar en' if op.get('action') == 'merge' else 'Asignar'
    return f'{verb} {where} {key} ← {origin}'.replace('  ', ' ')


def apply_enrichment(request: dict, ops, context: dict, variables: dict | None = None, strict: bool = True,
                     resolve_secret=None, secrets_used=None):
    """Modifies request {'path','headers','query','body'} in place. Returns (descriptions of applied ops, problems).

    strict=True raises EnrichmentError at the first problem (real runs: nothing is sent); strict=False collects
    the problems and keeps going (previews)."""
    applied, problems = [], []
    for number, op in enumerate(ops or [], 1):
        try:
            action, target, key = op.get('action'), op.get('target'), (op.get('path') or '').strip()
            value = resolve_source(op.get('source') or {}, context, variables or {}, resolve_secret, secrets_used) \
                if action in ('set', 'merge') else None
            if target == 'path':
                if action != 'set':
                    raise EnrichmentError('la ruta solo admite «Asignar»')
                request['path'] = _as_text(value)
            elif target in ('headers', 'query'):
                store = request[target]
                if action == 'remove':
                    store.pop(key, None)
                elif action == 'set':
                    store[key] = _as_text(value)
                elif isinstance(value, dict):
                    store.update({k: _as_text(v) for k, v in value.items()})
                else:
                    raise EnrichmentError('«Combinar» necesita que el origen sea un objeto')
            elif target == 'body':
                _apply_to_body(request, action, key, value)
            else:
                raise EnrichmentError(f'destino no soportado «{target}»')
            applied.append(describe_enrichment(op))
        except (EnrichmentError, ValueError) as exc:
            message = f'Enriquecimiento {number} ({describe_enrichment(op)}): {exc}'
            if strict:
                raise EnrichmentError(message)
            problems.append(message)
    return applied, problems


def _apply_to_body(request, action, key, value):
    if action == 'remove':
        if request['body'] is not None and key:
            remove_path(request['body'], key)
    elif action == 'set':
        if key in ('', '$'):
            request['body'] = value
        else:
            if request['body'] is None:
                request['body'] = {}
            set_path(request['body'], key, value)
    else:
        if not isinstance(value, dict):
            raise EnrichmentError('«Combinar» necesita que el origen sea un objeto')
        if request['body'] is None:
            request['body'] = {}
        if key in ('', '$'):
            if not isinstance(request['body'], dict):
                raise EnrichmentError('el body no es un objeto')
            request['body'].update(value)
        else:
            try:
                node = extract_path(request['body'], key)
            except PathError:
                node = None
            if not isinstance(node, dict):
                set_path(request['body'], key, {})
                node = extract_path(request['body'], key)
            node.update(value)
