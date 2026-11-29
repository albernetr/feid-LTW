"""What a component and an environment are (backend, frontend or both), their modules and tags (CR-6/CR-7), moved from
the v1 `core` as they were."""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlparse


def component_flags(component):
    """(is_backend, is_frontend): a component can be both at once — a full-stack monolith (Next.js with API
    routes, Django/Rails serving HTML and API from one process) is ONE deployable unit that does both, not
    two. Tolerant of records saved before this existed, which only had an exclusive `type` ('backend'|'frontend')."""
    if 'is_backend' in component or 'is_frontend' in component:
        return bool(component.get('is_backend')), bool(component.get('is_frontend'))
    legacy = component.get('type', 'backend')
    return legacy != 'frontend', legacy == 'frontend'


def component_kind_label(component):
    backend, frontend = component_flags(component)
    if backend and frontend:
        return 'Backend + Frontend'
    return 'Frontend' if frontend else 'Backend'


def component_module_group_ids(component):
    """Los Módulos de un componente. Tolerante de registros guardados antes de que un componente pudiera
    pertenecer a más de uno a la vez (que solo tenían `module_group_id`, singular)."""
    if 'module_group_ids' in component:
        return list(component['module_group_ids'] or [])
    legacy = component.get('module_group_id')
    return [legacy] if legacy else []


def environment_flags(env):
    """(is_backend, is_frontend): what this environment is meant to be used for. Unset (any environment saved
    before this existed) defaults to both — unrestricted, exactly the old behavior — so nothing that already
    worked silently stops being offered; narrowing it (e.g. a pure frontend dev server like :4200 that has no
    API of its own) is an explicit, opt-in choice."""
    return bool(env.get('is_backend', True)), bool(env.get('is_frontend', True))


def environment_kind_label(env):
    backend, frontend = environment_flags(env)
    if backend and frontend:
        return 'Backend + Frontend'
    if frontend:
        return 'Frontend'
    return 'Backend' if backend else 'Sin uso declarado'


def component_tags(component):
    """Las etiquetas (`tags`) que el propio contrato OpenAPI declara en sus operaciones — la misma
    clasificación que agrupa los endpoints en Swagger UI — para filtrar un catálogo grande sin inventar
    una jerarquía nueva encima."""
    seen = []
    for op in component.get('operations') or []:
        for tag in op.get('tags') or []:
            if tag not in seen:
                seen.append(tag)
    return sorted(seen)
