"""How an observed interface is named (CR-16): a request path as its template ('/api/users/42' ->
'/api/users/{id}') and the stable id of an interface of a project, module (environment), method and template."""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit

_UUID = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')


def template_regex(template: str) -> re.Pattern:
    parts = []
    for segment in template.strip('/').split('/'):
        parts.append('[^/]+' if re.fullmatch(r'\{[^/]+\}', segment) else re.escape(segment))
    return re.compile('^/' + '/'.join(parts) + '/?$')


def normalize_path(path: str, templates=()) -> str:
    """'/api/users/42' -> '/api/users/{id}' (uses the contract's templates when known)."""
    path = urlsplit(path).path or '/'
    for template in sorted(templates, key=lambda t: t.count('{')):
        if template_regex(template).match(path):
            return template
    out = []
    for segment in path.split('/'):
        if re.fullmatch(r'\d+', segment):
            out.append('{id}')
        elif _UUID.match(segment):
            out.append('{uuid}')
        elif re.fullmatch(r'[0-9a-fA-F]{16,}', segment):
            out.append('{hash}')
        else:
            out.append(segment)
    return '/'.join(out) or '/'


def interface_id(project_id: str, module: str, method: str, template: str) -> str:
    return hashlib.sha1(f'{project_id}|{module.strip().lower()}|{method.upper()}|{template}'.encode()).hexdigest()
