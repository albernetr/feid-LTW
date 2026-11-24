"""Category: one business "section" a Template can target (e.g. "Historia de usuario", "Suite"). Adding
a new business domain is a new row here, not a new class."""
from __future__ import annotations

import dataclasses
from enum import Enum
from typing import Optional

from .entity import Entity


class CategoryStatus(str, Enum):
    DRAFT = 'DRAFT'
    ACTIVE = 'ACTIVE'
    ARCHIVED = 'ARCHIVED'


@dataclasses.dataclass(kw_only=True)
class Category(Entity):
    entity_type: str = 'Category'
    status: CategoryStatus = CategoryStatus.DRAFT
    # None means this category belongs to the global library; any other value scopes it to that project.
    project_id: Optional[str] = None
    is_builtin: bool = False
    # Stable business key for system categories (e.g. 'category_user_story') -- separate from `id` on purpose:
    # `id` stays an opaque Identifier (never a name/slug someone has to remember), `code` is what code looks
    # up a well-known category by. None for a category a user created (nothing looks those up by a fixed key).
    code: Optional[str] = None
