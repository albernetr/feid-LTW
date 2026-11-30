"""Keeping an entity that comes from another installation, with the id it already has."""
from __future__ import annotations


def put(repository, entity) -> None:
    """Adds it, or replaces the one with its id."""
    (repository.add if repository.get(entity.id) is None else repository.update)(entity)
