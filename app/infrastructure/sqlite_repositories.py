"""SQLite adapter for the domain's repository ports (`app/domain/ports.py`) — the only place in this package
that imports `core.py`. Pure persistence: translates a `Category`/`Template` to/from the plain-dict rows
`core.py`'s generic save/get/list_items/delete already knows how to store, nothing else.

Transitional note (explicit, user-approved tradeoff for the duration of the Plantillas/Reportería merge):
`entity_type` keeps its normal class-discriminator default (`'Category'`/`'Template'`) for anything created
fresh through this adapter. During the one-time migration of the existing `spec_templates`/`report_layouts`
rows, the migration script may instead set it to a legacy reference (e.g. `'spec_templates:<old id>'`) so the
still-unmigrated content (`body`/`header`/`body`/`footer`) can be found later — this adapter does not
interpret `entity_type` at all, it only stores whatever value the caller put there. Once that content is
migrated into the approved `Region`/`Node`/`Source` model, `entity_type` goes back to being a pure
discriminator and this note is removed."""
from __future__ import annotations

import datetime as dt
from typing import List, Optional

from .. import core
from ..domain.category import Category, CategoryStatus
from ..domain.ports import CategoryRepository
from ..domain.template import Template, TemplateStatus, TemplateType


def _iso(value: Optional[dt.datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def _from_iso(value: Optional[str]) -> Optional[dt.datetime]:
    return dt.datetime.fromisoformat(value) if value else None


def _category_to_row(category: Category) -> dict:
    return {
        'id': category.id,
        'name': category.name,
        'description': category.description,
        'created_at': _iso(category.created_at),
        'updated_at': _iso(category.updated_at),
        'version': category.version,
        'entity_type': category.entity_type,
        'status': category.status.value,
        'project_id': category.project_id,
        'is_builtin': category.is_builtin,
    }


def _row_to_category(row: dict) -> Category:
    return Category(
        id=row['id'], name=row['name'], description=row.get('description'),
        created_at=_from_iso(row.get('created_at')), updated_at=_from_iso(row.get('updated_at')),
        version=row.get('version', 1), entity_type=row.get('entity_type', 'Category'),
        status=CategoryStatus(row.get('status', CategoryStatus.DRAFT.value)),
        project_id=row.get('project_id'), is_builtin=bool(row.get('is_builtin')),
    )


class SqliteCategoryRepository:
    _TABLE = 'categories'

    def get(self, category_id: str) -> Optional[Category]:
        row = core.get(self._TABLE, category_id)
        return _row_to_category(row) if row else None

    def list(self) -> List[Category]:
        return [_row_to_category(row) for row in core.list_items(self._TABLE)]

    def save(self, category: Category) -> Category:
        return _row_to_category(core.save(self._TABLE, _category_to_row(category)))

    def delete(self, category_id: str) -> None:
        core.delete(self._TABLE, category_id)


def _template_to_row(template: Template) -> dict:
    return {
        'id': template.id,
        'name': template.name,
        'description': template.description,
        'created_at': _iso(template.created_at),
        'updated_at': _iso(template.updated_at),
        'version': template.version,
        'entity_type': template.entity_type,
        'type': template.type.value,
        'category_id': template.category.id,
        'status': template.status.value,
        'project_id': template.project_id,
        'is_builtin': template.is_builtin,
        'cloned_from': template.cloned_from,
    }


class SqliteTemplateRepository:
    _TABLE = 'templates'

    def __init__(self, category_repository: CategoryRepository):
        self._categories = category_repository

    def _row_to_template(self, row: dict) -> Template:
        category = self._categories.get(row['category_id'])
        if category is None:
            raise ValueError(f"La plantilla «{row.get('name')}» referencia una categoría inexistente ({row['category_id']!r})")
        return Template(
            id=row['id'], name=row['name'], description=row.get('description'),
            created_at=_from_iso(row.get('created_at')), updated_at=_from_iso(row.get('updated_at')),
            version=row.get('version', 1), entity_type=row.get('entity_type', 'Template'),
            type=TemplateType(row['type']), category=category,
            status=TemplateStatus(row.get('status', TemplateStatus.DRAFT.value)),
            project_id=row.get('project_id'), is_builtin=bool(row.get('is_builtin')),
            cloned_from=row.get('cloned_from'),
        )

    def get(self, template_id: str) -> Optional[Template]:
        row = core.get(self._TABLE, template_id)
        return self._row_to_template(row) if row else None

    def list(self, project_id: Optional[str] = None) -> List[Template]:
        return [self._row_to_template(row) for row in core.list_project_items(self._TABLE, project_id)]

    def save(self, template: Template) -> Template:
        return self._row_to_template(core.save(self._TABLE, _template_to_row(template)))

    def delete(self, template_id: str) -> None:
        core.delete(self._TABLE, template_id)
