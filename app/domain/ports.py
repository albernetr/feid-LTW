"""Ports (interfaces) the domain declares and an infrastructure adapter implements — no SQLite, no NiceGUI,
no core.py import here. See docs/design/plantillas-dominio.md, section "Puertos".

`ContentRenderer` was removed: that job is already done by `ElementSchema.RenderSpec` (see
`app/domain/element_schema.py` and `app/domain_render.py`) — keeping both would be two designs competing for
the same role."""
from __future__ import annotations

from typing import Any, List, Optional, Protocol

from .category import Category
from feid_quality.modules.representation.domain.element_schema import FieldType
from feid_quality.modules.representation.domain.region import Region
from .template import Template


class CategoryRepository(Protocol):
    def get(self, category_id: str) -> Optional[Category]: ...
    def get_by_code(self, code: str) -> Optional[Category]: ...
    def list(self) -> List[Category]: ...
    def save(self, category: Category) -> Category: ...
    def delete(self, category_id: str) -> None: ...


class RegionRepository(Protocol):
    def get(self, region_id: str) -> Optional[Region]: ...
    def save(self, region: Region) -> Region: ...
    def delete(self, region_id: str) -> None: ...


class TemplateRepository(Protocol):
    def get(self, template_id: str) -> Optional[Template]: ...
    def list(self, project_id: Optional[str] = None) -> List[Template]: ...
    def save(self, template: Template) -> Template: ...
    def delete(self, template_id: str) -> None: ...


class FieldValueValidator(Protocol):
    """Valida la forma de un valor YA resuelto antes de usarlo como `elementData` -- distinto de
    `AttributeSpec` (que valida los atributos propios del `Element`, no datos externos resueltos)."""
    def validate(self, element_data: Any, field_type: FieldType) -> Optional[Any]: ...


class FieldCalculator(Protocol):
    """Parte del componente externo que resuelve `Source` (`attributes.sourceData`) -- fuera del modelo de
    dominio en sí, ver la nota de `Source` en docs/design/plantillas-dominio.md."""
    def compute(self, source_data: dict, record: Any) -> Any: ...
