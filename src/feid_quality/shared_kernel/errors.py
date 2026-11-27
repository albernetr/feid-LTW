"""Domain errors every module raises; the capability pipeline maps them to its error codes
(capability-registry.md section 4). Modules never know about the pipeline."""


class DomainError(Exception):
    """Base of every expected business error."""

    def __init__(self, message: str, **details):
        super().__init__(message)
        self.message = message
        self.details = details


class InvalidValue(DomainError):
    """A value breaks a domain rule that the input contract alone cannot express (e.g. a blank name)."""


class NotFound(DomainError):
    """The artifact does not exist in the project."""


class Conflict(DomainError):
    """The given revision is no longer the current one (optimistic concurrency)."""


class PreconditionFailed(DomainError):
    """A business rule prevents the operation."""


class ApprovalRequired(DomainError):
    """The actor may not apply this change directly; it must go through a change proposal."""


class ConnectorUnavailable(DomainError):
    """An external service is not authorized or does not answer (P12)."""
