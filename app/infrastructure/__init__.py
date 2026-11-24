"""Infrastructure layer: adapters that implement the domain's ports (`app/domain/ports.py`). This is the
only layer allowed to import `core.py`/sqlite — the domain itself (`app/domain/`) stays free of it."""
from .sqlite_repositories import SqliteCategoryRepository, SqliteRegionRepository, SqliteTemplateRepository

__all__ = ['SqliteCategoryRepository', 'SqliteRegionRepository', 'SqliteTemplateRepository']
