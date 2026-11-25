"""Bridge between the legacy storage (`spec_templates`/`report_layouts`, untouched) and the new domain model
(`app/domain/`, via `app/infrastructure/`) while the Plantillas/Reportería merge is in progress.

Nothing here touches `spec_templates`/`report_layouts` — it only PROJECTS their rows into the new `templates`
table as derived `Template` entities, so a page can list/filter/sort them the new way (by `Category`).
`sync_legacy_templates()` is idempotent and cheap enough to call on every page load (see its docstring): the
`templates`/`regions` tables it writes are entirely derived, never a second source of truth.

`report_layouts` content (`header`/`body`/`footer`) IS migrated for real, on every sync -- the legacy node
dict <-> `Element` adapters below (`element_from_legacy_node`/`legacy_node_from_element`) are lossless
(`Element.attributes` is the same dict minus `id`/`kind`/`children`), so a `Region` built this way round-trips
exactly back to the legacy shape `report_designer.py` edits. `spec_templates` content stays unmigrated on
purpose (out of scope -- Plantillas' own editor isn't touched), its Regions stay empty.

Transitional note (explicit, user-approved — see `app/infrastructure/sqlite_repositories.py`): the synced
`Template.entity_type` holds the legacy reference (`'spec_templates:<old id>'` / `'report_layouts:<old id>'`)
instead of the usual `'Template'` discriminator, so a caller can trace a row back to where its original
(`spec_templates`) row still lives. Parse it with `split_legacy_ref`.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import core
from .domain import (ELEMENT_SCHEMA, Category, CategoryStatus, Element, ElementKind, ElementSlot, Region, RegionName,
                     Template, TemplateStatus, TemplateType)
from .infrastructure import SqliteCategoryRepository, SqliteTemplateRepository

# Categorías del sistema (globales, builtin) -- id determinístico, en el orden en que deben verse como
# pestañas. `core.TEMPLATE_APPLIES_TO` ya tiene un valor propio para cada una de las 7 (ver
# LEGACY_APPLIES_TO_TO_CATEGORY abajo) -- 'report' queda como el legacy de compatibilidad para diseños
# guardados ANTES de que Suite/Caso ejecutable/Evidencia/Matriz tuvieran su propio valor, no se reusa para
# ninguno de esos 4 en código nuevo.
CATEGORY_SEEDS = (
    ('category_user_story', 'Historia de usuario'),
    ('category_test_case', 'Caso de prueba'),
    ('category_report', 'Reporte'),
    ('category_suite', 'Suite'),
    ('category_executable_case', 'Caso ejecutable'),
    ('category_evidence', 'Evidencia'),
    ('category_traceability_matrix', 'Matriz de trazabilidad'),
)
CATEGORY_ORDER = tuple(code for code, _ in CATEGORY_SEEDS)
# Valores: el `code` (no el `id`, que es opaco) de la categoría del sistema correspondiente. Los 7 (ver
# core.TEMPLATE_APPLIES_TO) -- 'suite'/'executable_case'/'evidence'/'traceability_matrix' son NUEVOS (antes
# todos caían en 'report'); un `applies_to='report'` ya guardado sigue cayendo en 'category_report' por
# compatibilidad, nunca se reescribe solo.
LEGACY_APPLIES_TO_TO_CATEGORY = {'user_story': 'category_user_story', 'test_case': 'category_test_case', 'report': 'category_report',
                                 'suite': 'category_suite', 'executable_case': 'category_executable_case',
                                 'evidence': 'category_evidence', 'traceability_matrix': 'category_traceability_matrix'}
# La inversa -- para un selector que ofrece Category reales (p. ej. report_designer.py's "Aplica a") y
# necesita, al elegir una, saber qué string legacy guardar en `report_layouts.applies_to`/
# `spec_templates.applies_to`.
CATEGORY_CODE_TO_APPLIES_TO = {code: applies_to for applies_to, code in LEGACY_APPLIES_TO_TO_CATEGORY.items()}


def split_legacy_ref(entity_type: str) -> Tuple[str, str]:
    """`'spec_templates:abc123'` -> `('spec_templates', 'abc123')` -- la tabla y el id ORIGINALES (viejos)."""
    table, _, legacy_id = entity_type.partition(':')
    return table, legacy_id


def ensure_builtin_categories() -> SqliteCategoryRepository:
    repo = SqliteCategoryRepository()
    for code, name in CATEGORY_SEEDS:
        if repo.get_by_code(code) is None:
            repo.save(Category(id=core.uid(), name=name, status=CategoryStatus.ACTIVE, is_builtin=True, code=code))
    return repo


# --- Adaptador legacy <-> Element (compartido con app/pages/report_designer.py) ------------------------------
def _make_slot(order: int, element: Element) -> ElementSlot:
    # `isComposite` se calcula acá (desde ElementSchema), no se le pide al caller que lo sepa -- el nodo
    # legacy no trae ese dato, `name` tampoco (no hay pérdida: ambos quedan sin valor, opcionales).
    return ElementSlot(order=order, is_composite=ELEMENT_SCHEMA[element.kind].allows_children, element=element)


def element_from_legacy_node(node: dict) -> Element:
    kind = ElementKind(node['kind'].upper())
    children = node.get('children') or []
    attributes = {k: v for k, v in node.items() if k not in ('id', 'kind', 'children')}
    return Element(id=node['id'], kind=kind, attributes=attributes,
                  children=[_make_slot(i, element_from_legacy_node(c)) for i, c in enumerate(children)])


def legacy_node_from_element(element: Element) -> dict:
    node = dict(element.attributes)
    node['id'] = element.id
    node['kind'] = element.kind.value.lower()
    ordered = sorted(element.children, key=lambda s: s.order)
    if ELEMENT_SCHEMA[element.kind].allows_children:
        node['children'] = [legacy_node_from_element(s.element) for s in ordered]
    return node


def region_from_legacy_nodes(nodes, region_id: str, template_id: str, name: RegionName) -> Region:
    return Region(id=region_id, template_id=template_id, name=name,
                 children=[_make_slot(i, element_from_legacy_node(n)) for i, n in enumerate(nodes or [])])


def legacy_nodes_from_region(region: Optional[Region]) -> list:
    if region is None:
        return []
    return [legacy_node_from_element(s.element) for s in sorted(region.children, key=lambda s: s.order)]


def _template_type_from_kind(kind: Optional[str]) -> TemplateType:
    return {'input': TemplateType.INPUT, 'mixed': TemplateType.MIXED}.get(kind, TemplateType.OUTPUT)


def _reuse_id(existing_region: Optional[Region]) -> str:
    # sync_legacy_templates() vuelve a armar el Template entero en cada corrida (upsert, no delete+create) --
    # hay que REUSAR el id de Region que ya existía, nunca generar uno nuevo cada vez, o cada carga del
    # listado dejaría la fila vieja huérfana (el template ya no la referencia, pero nadie la borra).
    return existing_region.id if existing_region is not None else core.uid()


def _body_region(nodes, existing_region: Optional[Region], template_id: str) -> Region:
    return region_from_legacy_nodes(nodes or [], _reuse_id(existing_region), template_id, RegionName.BODY)


def _optional_region(nodes, existing_region: Optional[Region], template_id: str, name: RegionName) -> Optional[Region]:
    # header/footer son opcionales de verdad: sin nodos, el resultado es None (ningún Encabezado/Pie), no
    # una Region vacía -- igual que decidimos para `Template.header`/`footer`.
    if not nodes:
        return None
    return region_from_legacy_nodes(nodes, _reuse_id(existing_region), template_id, name)


def sync_legacy_templates() -> None:
    """Reconstruye por completo las filas DERIVADAS de `templates`/`regions` a partir de `spec_templates`/
    `report_layouts` -- se puede llamar tantas veces como se quiera (p. ej. en cada carga de la pantalla de
    listado), siempre deja `templates` reflejando el estado actual de las dos tablas viejas, incluyendo
    desaparecer una fila cuando su original se borró. El contenido real de `report_layouts` se vuelve a
    migrar completo cada vez (barato: son diseños chicos) -- así nunca queda desactualizado, sin depender de
    que alguien abra cada diseño en el editor. Reusa los ids de Region que ya existían (ver `_reuse_id`) para
    no acumular filas huérfanas en cada corrida."""
    category_repo = ensure_builtin_categories()
    template_repo = SqliteTemplateRepository(category_repo)
    existing_by_id = {t.id: t for t in template_repo.list()}
    desired = {}
    for row in core.list_items('spec_templates'):
        tid = f"spec_templates:{row['id']}"
        existing = existing_by_id.get(tid)
        category = category_repo.get_by_code(LEGACY_APPLIES_TO_TO_CATEGORY.get(row['applies_to'], 'category_report'))
        desired[tid] = Template(
            id=tid, name=row['name'], description=row.get('description') or None, entity_type=tid,
            type=_template_type_from_kind(row.get('kind')), category=category,
            status=TemplateStatus.ACTIVE, project_id=row.get('project_id'), is_builtin=bool(row.get('is_builtin')),
            cloned_from=row.get('cloned_from'),
            # spec_templates (Plantillas) no se toca -- su contenido real sigue sin migrar a propósito: sin
            # header/footer (None), Cuerpo vacío.
            body=_body_region([], existing.body if existing else None, tid),
        )
    for row in core.list_items('report_layouts'):
        tid = f"report_layouts:{row['id']}"
        existing = existing_by_id.get(tid)
        category = category_repo.get_by_code(LEGACY_APPLIES_TO_TO_CATEGORY.get(row['applies_to'], 'category_report'))
        desired[tid] = Template(
            id=tid, name=row['name'], description=row.get('description') or None, entity_type=tid,
            type=_template_type_from_kind(row.get('kind')), category=category, status=TemplateStatus.ACTIVE,
            project_id=row.get('project_id'), is_builtin=False, cloned_from=None,
            header=_optional_region(row.get('header'), existing.header if existing else None, tid, RegionName.HEADER),
            body=_body_region(row.get('body'), existing.body if existing else None, tid),
            footer=_optional_region(row.get('footer'), existing.footer if existing else None, tid, RegionName.FOOTER),
        )
    for template in desired.values():
        template_repo.save(template)
    legacy_prefixes = ('spec_templates:', 'report_layouts:')
    for existing in template_repo.list():
        if existing.id not in desired and existing.entity_type.startswith(legacy_prefixes):
            template_repo.delete(existing.id)


def list_merged_templates() -> Tuple[List[Template], dict]:
    """`(templates, categories_by_code)` -- ya sincronizado, listo para que una página los filtre/agrupe por
    categoría (por su `code` ESTABLE, nunca por `id`, que es opaco) sin saber nada de `spec_templates`/
    `report_layouts`."""
    sync_legacy_templates()
    category_repo = SqliteCategoryRepository()
    template_repo = SqliteTemplateRepository(category_repo)
    categories_by_code = {c.code: c for c in category_repo.list() if c.code}
    return template_repo.list(), categories_by_code
