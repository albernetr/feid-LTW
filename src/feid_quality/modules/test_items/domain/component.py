"""What a component is (backend, frontend or both), the modules it belongs to and its tags (CR-5/CR-6), read from
its `definition`."""
from __future__ import annotations

from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed
from feid_quality.shared_kernel.http import HTTP_METHODS


def component_flags(component):
    """(is_backend, is_frontend): a component can be both at once — a full-stack monolith (Next.js with API
    routes, Django/Rails serving HTML and API from one process) is ONE deployable unit that does both, not
    two."""
    return bool(component.get('is_backend')), bool(component.get('is_frontend'))


def component_kind_label(component):
    backend, frontend = component_flags(component)
    if backend and frontend:
        return 'Backend + Frontend'
    return 'Frontend' if frontend else 'Backend'


def component_module_group_ids(component):
    """The modules a component belongs to (one or several)."""
    return list(component.get('module_group_ids') or [])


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


# --------------------------------------------------------------------------- what a component's catalog may hold

STATUS_LABELS = {'development': 'Desarrollo', 'qa': 'En pruebas (QA)', 'ready': 'Listo para producción',
                 'production': 'En producción'}


def checked_exposes(backend: bool, frontend: bool) -> tuple[bool, bool]:
    if not backend and not frontend:
        raise InvalidValue('El componente debe exponer backend, frontend, o ambos')
    return bool(backend), bool(frontend)


def _endpoint(method: str, path: str) -> tuple[str, str]:
    method = (method or '').strip().upper()
    if method not in HTTP_METHODS:
        raise InvalidValue('Método HTTP inválido')
    path = (path or '').strip()
    if not path:
        raise InvalidValue('La ruta es obligatoria')
    return method, path


def _needs_backend(definition: dict) -> None:
    if not component_flags(definition)[0]:
        raise PreconditionFailed('Este componente no expone backend.')


def with_operation(definition: dict, method: str, path: str, summary: str = '') -> dict:
    """An endpoint catalogued by hand, before (or without) a contract: it joins the same `operations` a contract
    fills, so «Crear caso» works the same for both — only what a contract declares (parameters, response schema)
    is missing."""
    _needs_backend(definition)
    method, path = _endpoint(method, path)
    operation = {'method': method, 'path': path, 'summary': (summary or '').strip(), 'parameters': [],
                 'requestBody': {}, 'responses': {}, 'tags': [], 'manual': True}
    return {**definition, 'operations': [*(definition.get('operations') or []), operation]}


def with_operation_changed(definition: dict, index: int, method: str, path: str, summary: str = '') -> dict:
    """Any operation of the catalog, from the contract or added by hand. One from the contract comes back as the
    contract says when it is imported again."""
    operations = list(definition.get('operations') or [])
    if not 0 <= index < len(operations):
        raise InvalidValue('Operación inexistente')
    method, path = _endpoint(method, path)
    operations[index] = {**operations[index], 'method': method, 'path': path, 'summary': (summary or '').strip()}
    return {**definition, 'operations': operations}


def without_operations(definition: dict, indices) -> dict:
    """Several operations out at once (an import with noise, what an exploration left)."""
    operations = list(definition.get('operations') or [])
    wanted = set(indices)
    if not wanted or any(not 0 <= i < len(operations) for i in wanted):
        raise InvalidValue('Operación inexistente')
    return {**definition, 'operations': [op for i, op in enumerate(operations) if i not in wanted]}


def with_views(definition: dict, views) -> dict:
    """Screens of a frontend catalogued (by hand or detected): that they exist and where they live."""
    if not component_flags(definition)[1]:
        raise PreconditionFailed('Este componente no expone frontend.')
    added = []
    for view in views:
        name = (view.get('name') or '').strip()
        if not name:
            raise InvalidValue('El nombre es obligatorio')
        added.append({'name': name, 'path': (view.get('path') or '').strip()})
    return {**definition, 'views': [*(definition.get('views') or []), *added]}


def without_view(definition: dict, index: int) -> dict:
    views = list(definition.get('views') or [])
    if not 0 <= index < len(views):
        raise InvalidValue('Vista inexistente')
    views.pop(index)
    return {**definition, 'views': views}


def with_contract(definition: dict, parsed: dict, tags=None, source_url: str | None = None) -> dict:
    """A contract's operations, version and servers on a component that exposes a backend; never its name, what
    it exposes, its modules or environments. With `tags`, only the operations that declare one of them. The
    operations added by hand stay, unless the contract declares the same one (method and path)."""
    _needs_backend(definition)
    operations = parsed['operations']
    wanted = set(tags or [])
    if wanted:
        operations = [op for op in operations if wanted & set(op.get('tags') or [])]
        if not operations:
            raise InvalidValue('Ninguna operación del contrato tiene esas etiquetas.')
    declared = {(op.get('method'), op.get('path')) for op in operations}
    operations = [*operations, *(op for op in definition.get('operations') or []
                                 if op.get('manual') and (op.get('method'), op.get('path')) not in declared)]
    changed = {**definition, 'operations': operations, 'version': parsed['version'], 'servers': parsed['servers'],
               'source_spec': parsed['source_spec'], 'manual': False}
    if source_url:
        changed['source_url'] = source_url
    return changed


def _segments(path: str) -> list[str]:
    return [s for s in (path or '').partition('?')[0].strip('/').split('/') if s]


def _is_slot(segment: str) -> bool:
    """A segment that stands for a value: {id} of a contract, :id of a client, {{id}} of a variable."""
    return segment.startswith((':', '{')) or (segment.startswith('{{') and segment.endswith('}}'))


def serves(definition: dict, method: str, path: str) -> dict | None:
    """The operation of a component (method and path template) a request calls, if it declares it."""
    wanted = _segments(path)
    for operation in definition.get('operations') or []:
        if str(operation.get('method') or '').upper() != (method or '').upper():
            continue
        template = _segments(operation.get('path') or '')
        if len(template) == len(wanted) and all(
                t == w or _is_slot(t) or _is_slot(w) for t, w in zip(template, wanted)):
            return operation
    return None


def component_for(components, method: str, path: str, environment_id: str | None):
    """(component, operation) that serves a request — those that run in its environment first; None if no component
    declares that operation, or if more than one does and nothing tells them apart (never a guess)."""
    found = [(c, op) for c in components if (op := serves(c.definition, method, path))]
    if environment_id:
        here = [(c, op) for c, op in found if environment_id in (c.definition.get('environment_ids') or [])]
        found = here or found
    return found[0] if len(found) == 1 else None
