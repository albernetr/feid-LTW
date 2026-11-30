"""Public facade of `test_items`: the only thing other modules and `capabilities` may import (R2)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Connection

from .application import items as _items
from .domain.component import component_kind_label
from .domain.item import TestItem, TestItemKind
from .infrastructure.persistence.item_repository import SqlTestItemRepository

__all__ = ['TestItem', 'TestItemKind', 'get_item', 'list_items', 'put_item', 'create_item', 'update_item', 'delete_item',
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


def put_item(connection: Connection, item: TestItem) -> TestItem:
    return _items.put(SqlTestItemRepository(connection), item)


def delete_item(connection: Connection, item_id: str) -> TestItem:
    return _items.delete(SqlTestItemRepository(connection), item_id)


def delete_for_project(connection: Connection, project_id: str) -> int:
    return SqlTestItemRepository(connection).delete_for_project(project_id)


from .application.openapi import operation_response_schema  # noqa: E402

__all__ += ['operation_response_schema']


# --------------------------------------------------------------------------- a component and its catalog (CR-6)

from .application import components as _components  # noqa: E402
from .application.openapi import MAX_SPEC_BYTES, contract_tags, module_base_url, parse_openapi  # noqa: E402
from .domain.component import (  # noqa: E402
    STATUS_LABELS as COMPONENT_STATUS_LABELS, component_flags, component_tags, with_contract, with_operation,
    with_operation_changed, with_views, without_operations, without_view)

__all__ += ['register_component', 'identify_component', 'classify_component', 'link_component_environments',
            'change_component_catalog', 'move_component', 'fetch_contract', 'COMPONENT_STATUS_LABELS',
            'component_flags', 'component_tags', 'with_contract', 'with_operation', 'with_operation_changed',
            'with_views', 'without_operations', 'without_view', 'MAX_SPEC_BYTES', 'contract_tags',
            'module_base_url', 'parse_openapi']


def register_component(connection: Connection, **fields) -> TestItem:
    return _components.register(SqlTestItemRepository(connection), **fields)


def identify_component(connection: Connection, item_id: str, **fields) -> TestItem:
    return _components.identify(SqlTestItemRepository(connection), item_id, **fields)


def classify_component(connection: Connection, item_id: str, **fields) -> TestItem:
    return _components.classify(SqlTestItemRepository(connection), item_id, **fields)


def link_component_environments(connection: Connection, item_id: str, **fields) -> TestItem:
    return _components.link_environments(SqlTestItemRepository(connection), item_id, **fields)


def change_component_catalog(connection: Connection, item_id: str, change, **fields) -> TestItem:
    return _components.change_catalog(SqlTestItemRepository(connection), item_id, change, **fields)


def move_component(connection: Connection, item_id: str, **fields) -> tuple[TestItem, dict]:
    return _components.move(SqlTestItemRepository(connection), item_id, **fields)


def fetch_contract(url: str) -> dict:
    """A contract from a direct link, a GitHub page or a Swagger UI/Redoc page: {raw, source_url, tried}."""
    from .infrastructure.openapi_fetch import fetch_openapi
    return fetch_openapi(url)
