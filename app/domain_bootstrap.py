"""Bridge between the legacy storage (`spec_templates`/`report_layouts`, untouched) and the new domain model
(`app/domain/`, via `app/infrastructure/`) while the Plantillas/Reportería merge is in progress.

Nothing here touches `spec_templates`/`report_layouts` — it only PROJECTS their rows into the new `templates`
table as read-mostly, derived `Template` entities, so a page can list/filter/sort them the new way (by
`Category`) without anyone having migrated real content yet. `sync_legacy_templates()` is idempotent and
cheap enough to call on every page load (see its docstring): the `templates` table it writes is entirely
derived, never a second source of truth.

Transitional note (explicit, user-approved — see `app/infrastructure/sqlite_repositories.py`): the synced
`Template.entity_type` holds the legacy reference (`'spec_templates:<old id>'` / `'report_layouts:<old id>'`)
instead of the usual `'Template'` discriminator, so a caller can trace a row back to where its real content
(`body` / `header`/`body`/`footer`) still lives. Parse it with `split_legacy_ref`.
"""
from __future__ import annotations

from typing import List, Tuple

from . import core
from .domain import Category, CategoryStatus, Region, RegionName, Template, TemplateStatus, TemplateType
from .infrastructure import SqliteCategoryRepository, SqliteTemplateRepository

# Categorías del sistema (globales, builtin) -- id determinístico, en el orden en que deben verse como
# pestañas. 'category_report' sigue siendo donde caen TODAS las plantillas/diseños de salida existentes
# (spec_templates kind='output', report_layouts) porque su `applies_to` de hoy no distingue Suite/Caso
# ejecutable/Evidencia/Matriz -- esas categorías nuevas empiezan vacías hasta que algo las use de verdad.
CATEGORY_SEEDS = (
    ('category_user_story', 'Historia de usuario'),
    ('category_test_case', 'Caso de prueba'),
    ('category_report', 'Reporte'),
    ('category_suite', 'Suite'),
    ('category_executable_case', 'Caso ejecutable'),
    ('category_evidence', 'Evidencia'),
    ('category_traceability_matrix', 'Matriz de trazabilidad'),
)
CATEGORY_ORDER = tuple(cat_id for cat_id, _ in CATEGORY_SEEDS)
LEGACY_APPLIES_TO_TO_CATEGORY = {'user_story': 'category_user_story', 'test_case': 'category_test_case', 'report': 'category_report'}


def split_legacy_ref(entity_type: str) -> Tuple[str, str]:
    """`'spec_templates:abc123'` -> `('spec_templates', 'abc123')` -- la tabla y el id ORIGINALES (viejos)."""
    table, _, legacy_id = entity_type.partition(':')
    return table, legacy_id


def ensure_builtin_categories() -> SqliteCategoryRepository:
    repo = SqliteCategoryRepository()
    for cat_id, name in CATEGORY_SEEDS:
        if repo.get(cat_id) is None:
            repo.save(Category(id=cat_id, name=name, status=CategoryStatus.ACTIVE, is_builtin=True))
    return repo


def _empty_regions(template_id: str) -> dict:
    # El contenido real (spec_templates.body / report_layouts.header-body-footer) sigue sin migrar -- estas
    # Regions quedan vacías a propósito, ver la nota de `entity_type` arriba.
    return {
        'header': Region(id=f'{template_id}:header', name=RegionName.HEADER),
        'body': Region(id=f'{template_id}:body', name=RegionName.BODY),
        'footer': Region(id=f'{template_id}:footer', name=RegionName.FOOTER),
    }


def sync_legacy_templates() -> None:
    """Reconstruye por completo las filas DERIVADAS de `templates` a partir de `spec_templates`/
    `report_layouts` -- se puede llamar tantas veces como se quiera (p. ej. en cada carga de la pantalla de
    listado), siempre deja `templates` reflejando el estado actual de las dos tablas viejas, incluyendo
    desaparecer una fila cuando su original se borró."""
    category_repo = ensure_builtin_categories()
    template_repo = SqliteTemplateRepository(category_repo)
    desired = {}
    for row in core.list_items('spec_templates'):
        tid = f"spec_templates:{row['id']}"
        category = category_repo.get(LEGACY_APPLIES_TO_TO_CATEGORY.get(row['applies_to'], 'category_report'))
        desired[tid] = Template(
            id=tid, name=row['name'], description=row.get('description') or None, entity_type=tid,
            type=TemplateType.INPUT if row.get('kind') == 'input' else TemplateType.OUTPUT, category=category,
            status=TemplateStatus.ACTIVE, project_id=row.get('project_id'), is_builtin=bool(row.get('is_builtin')),
            cloned_from=row.get('cloned_from'), **_empty_regions(tid),
        )
    for row in core.list_items('report_layouts'):
        tid = f"report_layouts:{row['id']}"
        category = category_repo.get(LEGACY_APPLIES_TO_TO_CATEGORY.get(row['applies_to'], 'category_report'))
        desired[tid] = Template(
            id=tid, name=row['name'], description=row.get('description') or None, entity_type=tid,
            type=TemplateType.OUTPUT, category=category, status=TemplateStatus.ACTIVE,
            project_id=row.get('project_id'), is_builtin=False, cloned_from=None, **_empty_regions(tid),
        )
    for template in desired.values():
        template_repo.save(template)
    legacy_prefixes = ('spec_templates:', 'report_layouts:')
    for existing in template_repo.list():
        if existing.id not in desired and existing.entity_type.startswith(legacy_prefixes):
            template_repo.delete(existing.id)


def list_merged_templates() -> Tuple[List[Template], dict]:
    """`(templates, categories_by_id)` -- ya sincronizado, listo para que una página los filtre/agrupe por
    categoría sin saber nada de `spec_templates`/`report_layouts`."""
    sync_legacy_templates()
    category_repo = SqliteCategoryRepository()
    template_repo = SqliteTemplateRepository(category_repo)
    categories_by_id = {c.id: c for c in category_repo.list()}
    return template_repo.list(), categories_by_id
