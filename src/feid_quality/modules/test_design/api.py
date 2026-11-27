"""Public facade of `test_design`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import specifications as _specifications
from .application.specifications import NextCode
from .domain.specification import FREE_STATUSES, Source, TestSpecification, TestStep, TestType
from .infrastructure.persistence.specification_repository import SqlSpecificationRepository

__all__ = [
    'TestSpecification', 'TestStep', 'TestType', 'Source', 'FREE_STATUSES', 'NextCode', 'get_specification',
    'list_specifications', 'code_owner', 'count_with_schema', 'create_specification', 'update_specification',
    'transition_specification', 'approve_specification', 'archive_specification', 'delete_specification',
    'number_uncoded', 'migrate_specification',
]


def get_specification(connection: Connection, specification_id: str) -> TestSpecification | None:
    return SqlSpecificationRepository(connection).get(specification_id)


def list_specifications(connection: Connection, project_id: str) -> list[TestSpecification]:
    """Newest first."""
    return SqlSpecificationRepository(connection).list(project_id)


def code_owner(connection: Connection, project_id: str, code: str) -> str | None:
    return SqlSpecificationRepository(connection).code_owner(project_id, code)


def count_with_schema(connection: Connection, schema_ref: str, schema_version: int) -> int:
    """How many specifications were captured with that schema version."""
    return SqlSpecificationRepository(connection).count_with_schema(schema_ref, schema_version)


def create_specification(connection: Connection, next_code: NextCode, **fields) -> TestSpecification:
    return _specifications.create(SqlSpecificationRepository(connection), next_code, **fields)


def update_specification(connection: Connection, specification_id: str, **fields) -> TestSpecification:
    return _specifications.update(SqlSpecificationRepository(connection), specification_id, **fields)


def transition_specification(connection: Connection, specification_id: str, status, **fields) -> TestSpecification:
    return _specifications.transition(SqlSpecificationRepository(connection), specification_id, status, **fields)


def approve_specification(connection: Connection, specification_id: str, **fields) -> TestSpecification:
    return _specifications.approve(SqlSpecificationRepository(connection), specification_id, **fields)


def archive_specification(connection: Connection, specification_id: str, **fields) -> TestSpecification:
    return _specifications.archive(SqlSpecificationRepository(connection), specification_id, **fields)


def delete_specification(connection: Connection, specification_id: str) -> TestSpecification:
    return _specifications.delete(SqlSpecificationRepository(connection), specification_id)


def number_uncoded(connection: Connection, project_id: str, next_code: NextCode) -> list[TestSpecification]:
    return _specifications.number_uncoded(SqlSpecificationRepository(connection), project_id, next_code)


def migrate_specification(connection: Connection, specification: TestSpecification) -> str:
    return _specifications.migrate(SqlSpecificationRepository(connection), specification)
