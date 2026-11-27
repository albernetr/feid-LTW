"""The only errors a caller of a capability ever sees (capability-registry.md section 4)."""
from __future__ import annotations

from enum import Enum

from pydantic import ValidationError

from feid_quality.shared_kernel import errors as domain


class ErrorCode(str, Enum):
    VALIDATION_ERROR = 'VALIDATION_ERROR'
    NOT_FOUND = 'NOT_FOUND'
    CONFLICT = 'CONFLICT'
    PRECONDITION_FAILED = 'PRECONDITION_FAILED'
    FORBIDDEN = 'FORBIDDEN'
    APPROVAL_REQUIRED = 'APPROVAL_REQUIRED'
    CONNECTOR_UNAVAILABLE = 'CONNECTOR_UNAVAILABLE'
    INTERNAL = 'INTERNAL'


class CapabilityError(Exception):
    def __init__(self, code: ErrorCode, message: str, *, errors: list[dict] | None = None,
                 details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.errors = errors or []     # [{'path': '$.criteria[0].text', 'message': ...}]
        self.details = details or {}

    def to_dict(self) -> dict:
        return {'code': self.code.value, 'message': self.message, 'errors': self.errors, 'details': self.details}


_DOMAIN_CODES = {
    domain.InvalidValue: ErrorCode.VALIDATION_ERROR,
    domain.NotFound: ErrorCode.NOT_FOUND,
    domain.Conflict: ErrorCode.CONFLICT,
    domain.PreconditionFailed: ErrorCode.PRECONDITION_FAILED,
    domain.ApprovalRequired: ErrorCode.APPROVAL_REQUIRED,
    domain.ConnectorUnavailable: ErrorCode.CONNECTOR_UNAVAILABLE,
}


def json_path(location: tuple) -> str:
    path = '$'
    for part in location:
        path += f'[{part}]' if isinstance(part, int) else f'.{part}'
    return path


def from_validation(exc: ValidationError, *, prefix: tuple = ()) -> CapabilityError:
    errors = [{'path': json_path(prefix + tuple(e['loc'])), 'message': e['msg']} for e in exc.errors()]
    return CapabilityError(ErrorCode.VALIDATION_ERROR, 'La entrada no cumple el contrato de la capacidad.',
                           errors=errors)


def from_exception(exc: Exception) -> CapabilityError:
    if isinstance(exc, CapabilityError):
        return exc
    if isinstance(exc, ValidationError):
        return from_validation(exc)
    if isinstance(exc, domain.DomainError):
        code = next((c for kind, c in _DOMAIN_CODES.items() if isinstance(exc, kind)), ErrorCode.PRECONDITION_FAILED)
        return CapabilityError(code, exc.message, details=exc.details)
    return CapabilityError(ErrorCode.INTERNAL, 'Error inesperado; quedó registrado en la auditoría.',
                           details={'type': type(exc).__name__})
