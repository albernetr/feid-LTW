"""The JSONPath subset every engine speaks: `$.a.b[0]['k'][*]` (and the legacy `a.b.0`). Read, set and remove a
value, and compare two JSON values for people. Moved from the v1 `core` (ADR-0004)."""
from __future__ import annotations

import json
import re

__all__ = ['PathError', 'tokens', 'extract_path', 'set_path', 'remove_path', 'prune_schema_path', 'json_diff']


class PathError(KeyError):
    """The path does not exist in the value."""


_TOKEN = re.compile(r"\[(\d+|\*)\]|\['([^']*)'\]|\[\"([^\"]*)\"\]|\.?([^.\[\]]+)")


def _strip(path: str | None) -> str:
    path = (path or '').strip()
    return path[1:] if path.startswith('$') else path


def tokens(path: str | None) -> list[tuple[str, object]]:
    """('k', key), ('i', index) or ('*', None) for each segment."""
    found = []
    for match in _TOKEN.finditer(_strip(path)):
        index, single, double, name = match.groups()
        if index == '*':
            found.append(('*', None))
        elif index is not None:
            found.append(('i', int(index)))
        else:
            found.append(('k', single if single is not None else double if double is not None else name))
    return found


def extract_path(data, path):
    """The value at `path`; a list when the path has `[*]`. Raises PathError if missing."""
    path = _strip(path)
    current = [data]
    wildcard = False
    for match in _TOKEN.finditer(path):
        index, single, double, name = match.groups()
        next_values = []
        for node in current:
            if index == '*':
                if not isinstance(node, list):
                    raise PathError(path)
                next_values.extend(node)
                wildcard = True
            elif index is not None or (name is not None and name.isdigit() and isinstance(node, list)):
                position = int(index if index is not None else name)
                if not isinstance(node, list) or position >= len(node):
                    raise PathError(path)
                next_values.append(node[position])
            else:
                key = single if single is not None else double if double is not None else name
                if not isinstance(node, dict) or key not in node:
                    raise PathError(path)
                next_values.append(node[key])
        current = next_values
    return current if wildcard else current[0]


def set_path(data, path, value):
    """Sets (creating intermediate objects) the value at `path`: $.a.b, $.a[0].c."""
    parts = tokens(path)
    if not parts:
        raise ValueError('La ruta no puede estar vacía')
    node = data
    for position, (kind, key) in enumerate(parts):
        last = position == len(parts) - 1
        following = None if last else parts[position + 1][0]
        if kind == '*':
            raise ValueError('«[*]» no se puede usar para asignar')
        if kind == 'k' and isinstance(node, list) and str(key).isdigit():
            kind, key = 'i', int(key)
        if kind == 'k':
            if not isinstance(node, dict):
                raise ValueError(f'No se puede asignar «{key}» porque el valor anterior no es un objeto')
            if last:
                node[key] = value
            else:
                if key not in node or node[key] is None:
                    node[key] = [] if following == 'i' else {}
                elif not isinstance(node[key], (dict, list)):
                    raise ValueError(f'«{key}» ya tiene un valor que no es un objeto ni una lista; no se sobrescribe')
                node = node[key]
        else:
            if not isinstance(node, list):
                raise ValueError(f'No se puede usar el índice [{key}] porque el valor anterior no es una lista')
            if key > len(node):
                raise ValueError(f'Índice [{key}] fuera de rango (la lista tiene {len(node)} elementos)')
            if key == len(node):
                node.append(value if last else ([] if following == 'i' else {}))
            elif last:
                node[key] = value
            if not last:
                node = node[key]
                if not isinstance(node, (dict, list)):
                    raise ValueError(f'El elemento [{key}] no es un objeto ni una lista')
    return data


def remove_path(data, path):
    """Deletes the value(s) at `path` (supports [*]); missing paths are ignored."""
    parts = tokens(path)

    def walk(node, i):
        kind, value = parts[i]
        last = i == len(parts) - 1
        if kind == '*':
            if isinstance(node, list):
                if last:
                    node.clear()
                else:
                    for item in node:
                        walk(item, i + 1)
            return
        if isinstance(node, list) and (kind == 'i' or (kind == 'k' and str(value).isdigit())):
            position = int(value)
            if position < len(node):
                if last:
                    del node[position]
                else:
                    walk(node[position], i + 1)
            return
        if kind == 'k' and isinstance(node, dict) and value in node:
            if last:
                del node[value]
            else:
                walk(node[value], i + 1)
    if parts:
        walk(data, 0)
    return data


def prune_schema_path(schema, parts):
    """Descends a JSON Schema through `properties`/`items` following a path's tokens and drops the leaf property
    from `properties` and `required`: the schema counterpart of removing that path from the body, so an ignored
    field is optional and unchecked instead of having to be absent."""
    if not parts or not isinstance(schema, dict):
        return
    kind, value = parts[0]
    if kind in ('i', '*'):
        prune_schema_path(schema.get('items') or {}, parts[1:])
        return
    props = schema.get('properties')
    if not isinstance(props, dict) or value not in props:
        return
    if len(parts) == 1:
        props.pop(value, None)
        if isinstance(schema.get('required'), list):
            schema['required'] = [r for r in schema['required'] if r != value]
    else:
        prune_schema_path(props[value], parts[1:])


def json_diff(expected, actual, path='$', limit=10):
    """Human-readable differences between two JSON values (the first `limit`)."""
    found = []

    def walk(a, b, where):
        if len(found) >= limit:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in a:
                if key not in b:
                    found.append(f'{where}.{key}: falta en la respuesta')
                else:
                    walk(a[key], b[key], f'{where}.{key}')
            for key in b:
                if key not in a:
                    found.append(f'{where}.{key}: campo nuevo en la respuesta')
        elif isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                found.append(f'{where}: longitud {len(b)} (esperada {len(a)})')
            for index, (x, y) in enumerate(zip(a, b)):
                walk(x, y, f'{where}[{index}]')
        elif a != b or type(a) is not type(b):
            found.append(f'{where}: obtenido {json.dumps(b, ensure_ascii=False)[:80]} '
                         f'(esperado {json.dumps(a, ensure_ascii=False)[:80]})')
    walk(expected, actual, path)
    return found[:limit]
