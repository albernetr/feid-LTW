"""Public facade of `materialization`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import implementations as _implementations
from .application.implementations import implementation_id_for
from .domain.implementation import HTTP_METHODS, ImplementationStep, StepKind, TestImplementation, clean_technical
from .infrastructure.persistence.implementation_repository import SqlImplementationRepository

__all__ = [
    'TestImplementation', 'ImplementationStep', 'StepKind', 'HTTP_METHODS', 'clean_technical',
    'implementation_id_for', 'get_implementation', 'implementations_of', 'list_implementations',
    'save_for_specification', 'delete_for_specification', 'migrate_implementation',
]


def get_implementation(connection: Connection, implementation_id: str) -> TestImplementation | None:
    return SqlImplementationRepository(connection).get(implementation_id)


def implementations_of(connection: Connection, specification_id: str) -> list[TestImplementation]:
    return SqlImplementationRepository(connection).for_specification(specification_id)


def list_implementations(connection: Connection, project_id: str) -> list[TestImplementation]:
    return SqlImplementationRepository(connection).list(project_id)


def save_for_specification(connection: Connection, **fields):
    return _implementations.save_for_specification(SqlImplementationRepository(connection), **fields)


def delete_for_specification(connection: Connection, specification_id: str) -> list[TestImplementation]:
    return _implementations.delete_for_specification(SqlImplementationRepository(connection), specification_id)


def migrate_implementation(connection: Connection, implementation: TestImplementation) -> str:
    return _implementations.migrate(SqlImplementationRepository(connection), implementation)
