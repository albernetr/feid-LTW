"""The chain every capability call goes through (capability-registry.md section 2). No entry point skips a
step: a screen and an agent calling the same capability follow exactly the same path.

1. actor (given by the entry point)    2. authorize    3. autonomy policy    4. validate the contract
5. execute in one transaction          6. versions + audit                   7. publish events (outbox)

READ and SUGGEST run in a transaction that is always rolled back, so they cannot persist anything even by
mistake. The audit event of a successful write is part of its transaction; every other audit event
(success of a read, denial, failure) is written in a transaction of its own."""
from __future__ import annotations

import logging
import uuid
from typing import Any, Callable

from pydantic import BaseModel, ValidationError
from sqlalchemy import Engine

from feid_quality.modules.governance import api as governance
from feid_quality.modules.projects import api as projects
from feid_quality.modules.traceability import api as traceability
from feid_quality.platform.messaging.outbox import EventBus, append_event
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.errors import NotFound

from . import idempotency
from .context import CapabilityContext
from .descriptor import Capability
from .errors import CapabilityError, ErrorCode, from_exception, from_validation
from .registry import CapabilityRegistry

_log = logging.getLogger(__name__)

Authorizer = Callable[[governance.Actor, Capability, 'str | None'], bool]


def allow_all(actor: governance.Actor, capability: Capability, project_id: str | None) -> bool:
    """First cut (capability-registry.md section 9): every authenticated actor may use the capabilities of its
    projects; non-human actors are narrowed by the autonomy policy. Roles per project come later."""
    return True


class CapabilityPipeline:
    def __init__(self, registry: CapabilityRegistry, engine: Engine, *, events: EventBus | None = None,
                 authorize: Authorizer = allow_all) -> None:
        self.registry = registry
        self.engine = engine
        self.events = events or EventBus()
        self._authorize = authorize

    def invoke(self, capability_id: str, payload: dict | None = None, *, actor: governance.Actor,
               project_id: str | None = None, correlation_id: str | None = None,
               idempotency_key: str | None = None) -> dict:
        """Runs the capability and returns its output as JSON-ready data, or raises `CapabilityError`."""
        correlation_id = correlation_id or str(uuid.uuid4())
        audit = _AuditTrail(self.engine, actor, capability_id, project_id, correlation_id)
        try:
            capability = self.registry.get(capability_id)
        except CapabilityError as exc:
            audit.failure(exc)
            raise

        # 2. authorize
        if not self._authorize(actor, capability, project_id):
            raise audit.failure(CapabilityError(ErrorCode.FORBIDDEN, 'El actor no puede usar esta capacidad aquí.'))
        # 3. autonomy policy
        decision = governance.decide_autonomy(actor, capability.effect, capability.id)
        if decision.decision is governance.Decision.DENY:
            raise audit.failure(CapabilityError(ErrorCode.FORBIDDEN, decision.reason))
        if decision.decision is governance.Decision.PROPOSE:
            # ChangeProposal storage arrives with its first use; until then the call is refused, never applied.
            raise audit.failure(CapabilityError(ErrorCode.APPROVAL_REQUIRED, decision.reason))
        # 4. validate
        if capability.requires_project and not project_id:
            raise audit.failure(CapabilityError(ErrorCode.VALIDATION_ERROR, 'Esta capacidad necesita un proyecto.',
                                                errors=[{'path': '$.project_id', 'message': 'Requerido'}]))
        if capability.effect.writes and not actor.is_human and not idempotency_key:
            raise audit.failure(CapabilityError(
                ErrorCode.VALIDATION_ERROR, 'Un actor no humano debe enviar idempotency_key en las escrituras.',
                errors=[{'path': '$.idempotency_key', 'message': 'Requerido'}]))
        try:
            data = capability.input_model.model_validate(payload or {})
        except ValidationError as exc:
            raise audit.failure(from_validation(exc))

        if capability.effect.writes and idempotency_key:
            with self.engine.connect() as connection:
                stored = idempotency.stored_response(connection, actor.id, idempotency_key)
            if stored is not None:
                stored_capability, response = stored
                if stored_capability != capability.id:
                    raise audit.failure(CapabilityError(
                        ErrorCode.CONFLICT, 'La idempotency_key ya se usó con otra capacidad.',
                        details={'capability_id': stored_capability}))
                audit.success(details={'replayed': True})
                return response

        # 5. execute, 6. versions + audit, 7. outbox
        connection = self.engine.connect()
        transaction = connection.begin()
        context = CapabilityContext(capability=capability, actor=actor, project_id=project_id,
                                    correlation_id=correlation_id, connection=connection,
                                    may_change_approved=decision.may_change_approved)
        try:
            if project_id and projects.get_project(connection, project_id) is None:
                raise NotFound('El proyecto ya no existe', project_id=project_id)   # deleted elsewhere, a stale link
            result = capability.handler(context, data)
            output = _output(capability, result)
            if capability.effect.writes:
                origin = traceability.VersionOrigin.USER if actor.is_human else traceability.VersionOrigin.AGENT
                for version in context.versions:
                    traceability.record_artifact_version(
                        connection, artifact_type=version.artifact_type, artifact_id=version.artifact_id,
                        version=version.version, snapshot=version.snapshot, origin=origin, created_by=actor.id,
                        created_at=utc_now(), change_summary=version.change_summary)
                for event in context.events:
                    append_event(connection, event_type=event.event_type, aggregate_type=event.aggregate_type,
                                 aggregate_id=event.aggregate_id, payload=event.payload, correlation_id=correlation_id)
                if idempotency_key:
                    idempotency.store_response(connection, actor.id, idempotency_key, capability.id, output)
                audit.success(connection=connection, artifact=context.artifact)
                transaction.commit()
            else:
                transaction.rollback()
        except Exception as exc:
            transaction.rollback()
            error = from_exception(exc)
            if error.code is ErrorCode.INTERNAL:
                _log.exception('Capability %s failed', capability.id)
            raise audit.failure(error, artifact=context.artifact) from exc
        finally:
            connection.close()

        if capability.effect.writes:
            if context.events:
                self._dispatch()
        else:
            audit.success(artifact=context.artifact)
        return output

    def _dispatch(self) -> None:
        try:
            self.events.dispatch_pending(self.engine)
        except Exception:   # delivery problems never undo a committed capability; events stay pending
            _log.exception('Event dispatch failed')


def _output(capability: Capability, result: Any) -> dict:
    if isinstance(result, BaseModel):
        result = result.model_dump()
    try:
        return capability.output_model.model_validate(result).model_dump(mode='json')
    except ValidationError as exc:
        raise RuntimeError(f'{capability.id} returned an output that breaks its contract: {exc}') from exc


class _AuditTrail:
    """Step 6, always: also when the capability does not exist, is denied or fails."""

    def __init__(self, engine: Engine, actor, capability_id: str, project_id, correlation_id: str) -> None:
        self._engine = engine
        self._fields = {'actor_id': actor.id, 'capability_id': capability_id, 'project_id': project_id,
                        'correlation_id': correlation_id}
        self._actor_kind = actor.kind.value

    def success(self, *, connection=None, artifact=None, details: dict | None = None) -> None:
        self._write(governance.AuditOutcome.SUCCESS, connection, artifact, details or {})

    def failure(self, error: CapabilityError, *, artifact=None) -> CapabilityError:
        outcome = governance.AuditOutcome.DENIED if error.code in (ErrorCode.FORBIDDEN, ErrorCode.APPROVAL_REQUIRED) \
            else governance.AuditOutcome.ERROR
        details = {'code': error.code.value, 'message': error.message}
        if error.errors:
            details['errors'] = error.errors
        self._write(outcome, None, artifact, details)
        return error

    def _write(self, outcome, connection, artifact, details: dict) -> None:
        artifact_type, artifact_id, artifact_version = artifact or (None, None, None)
        fields = dict(self._fields, occurred_at=utc_now(), outcome=outcome, artifact_type=artifact_type,
                      artifact_id=artifact_id, artifact_version=artifact_version,
                      details=dict(details, actor_kind=self._actor_kind))
        if connection is not None:
            governance.record_audit_event(connection, **fields)
            return
        try:
            with self._engine.begin() as own:
                governance.record_audit_event(own, **fields)
        except Exception:   # an unreachable audit store must not hide the original answer; it is logged
            _log.exception('Audit event could not be written: %s', fields)
