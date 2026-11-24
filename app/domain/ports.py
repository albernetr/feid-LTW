"""Ports (interfaces) the domain declares and an infrastructure adapter implements — no SQLite, no NiceGUI,
no core.py import here. See docs/design/plantillas-dominio.md, section "Puertos"."""
from __future__ import annotations

from typing import Any, List, Optional, Protocol

from .category import Category
from .field_node import FieldType
from .template import Template


class CategoryRepository(Protocol):
    def get(self, category_id: str) -> Optional[Category]: ...
    def list(self) -> List[Category]: ...
    def save(self, category: Category) -> Category: ...
    def delete(self, category_id: str) -> None: ...


class TemplateRepository(Protocol):
    def get(self, template_id: str) -> Optional[Template]: ...
    def list(self, project_id: Optional[str] = None) -> List[Template]: ...
    def save(self, template: Template) -> Template: ...
    def delete(self, template_id: str) -> None: ...


class FieldValueValidator(Protocol):
    def validate(self, value: Any, field_type: FieldType) -> Optional[Any]: ...


class ContentRenderer(Protocol):
    def render(self, value: Any, field_type: FieldType) -> List[Any]: ...

# `FieldCalculator` (compute(source: ComputedSource, record) -> Content) sigue fuera -- depende de
# `Source`, que queda excluida de esta ronda. Ver docs/design/plantillas-dominio.md.
