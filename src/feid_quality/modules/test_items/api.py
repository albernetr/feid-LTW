"""Public facade of `test_items`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from .application import items as _items
from .domain.component import component_kind_label
from .domain.item import TestItem, TestItemKind
from .infrastructure.persistence.item_repository import SqlTestItemRepository

__all__ = ['TestItem', 'TestItemKind', 'get_item', 'list_items', 'create_item', 'update_item', 'delete_item',
           'delete_for_project', 'component_kind_label']


def get_item(connection: Connection, item_id: str) -> TestItem | None:
    return SqlTestItemRepository(connection).get(item_id)


def list_items(connection: Connection, project_id: str | None = None,
               kind: TestItemKind | None = None) -> list[TestItem]:
    """Newest first."""
    return SqlTestItemRepository(connection).list(project_id, kind)


def create_item(connection: Connection, *, project_id: str, kind: TestItemKind, name: str, by: str, at: dt.datetime,
                **fields) -> TestItem:
    return _items.create(SqlTestItemRepository(connection), project_id=project_id, kind=kind, name=name, by=by, at=at,
                         **fields)


def update_item(connection: Connection, item_id: str, *, by: str, at: dt.datetime, **fields) -> TestItem:
    return _items.update(SqlTestItemRepository(connection), item_id, by=by, at=at, **fields)


def delete_item(connection: Connection, item_id: str) -> TestItem:
    return _items.delete(SqlTestItemRepository(connection), item_id)


def delete_for_project(connection: Connection, project_id: str) -> int:
    return SqlTestItemRepository(connection).delete_for_project(project_id)


from .application.openapi import operation_response_schema  # noqa: E402

__all__ += ['operation_response_schema']
