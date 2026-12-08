"""Public facade of `materialization`: the only thing other modules and `capabilities` may import (R2).
Reads take a connection; writes are called by capabilities inside their unit of work."""
from __future__ import annotations

from sqlalchemy import Connection

from .application import implementations as _implementations
from .application.implementations import implementation_id_for, is_own
from .domain.assertions import ASSERTION_TYPES, JSON_TYPES
from .domain.codegen import steps_from_codegen
from .domain.ui_steps import LOCATOR_KINDS, STEP_ACTIONS, ui_steps_problems
from .domain.implementation import PROOF_KEYS, StepKind, TestImplementation, clean_technical
from .infrastructure.persistence.implementation_repository import SqlImplementationRepository

__all__ = [
    'put_implementation',
    'TestImplementation', 'StepKind', 'PROOF_KEYS', 
    'clean_technical', 'ASSERTION_TYPES', 'JSON_TYPES', 
    'implementation_id_for', 'is_own', 'get_implementation', 'implementations_of',
    'list_implementations', 'save_for_specification', 'create_implementation', 'update_implementation',
    'delete_implementation', 'release_specification', 'delete_for_project', 'STEP_ACTIONS', 'LOCATOR_KINDS', 'ui_steps_problems', 'steps_from_codegen',
]


def get_implementation(connection: Connection, implementation_id: str) -> TestImplementation | None:
    return SqlImplementationRepository(connection).get(implementation_id)


def implementations_of(connection: Connection, specification_id: str) -> list[TestImplementation]:
    return SqlImplementationRepository(connection).for_specification(specification_id)


def list_implementations(connection: Connection, project_id: str) -> list[TestImplementation]:
    return SqlImplementationRepository(connection).list(project_id)


def save_for_specification(connection: Connection, **fields):
    return _implementations.save_for_specification(SqlImplementationRepository(connection), **fields)


def create_implementation(connection: Connection, **fields) -> TestImplementation:
    return _implementations.create(SqlImplementationRepository(connection), **fields)


def update_implementation(connection: Connection, implementation_id: str, **fields):
    return _implementations.update(SqlImplementationRepository(connection), implementation_id, **fields)


def delete_implementation(connection: Connection, implementation_id: str) -> TestImplementation:
    return _implementations.delete(SqlImplementationRepository(connection), implementation_id)


def release_specification(connection: Connection, specification_id: str, **fields):
    return _implementations.release_specification(SqlImplementationRepository(connection), specification_id,
                                                  **fields)


def delete_for_project(connection: Connection, project_id: str) -> list[TestImplementation]:
    return _implementations.delete_for_project(SqlImplementationRepository(connection), project_id)


def put_implementation(connection: Connection, implementation: TestImplementation) -> TestImplementation:
    return _implementations.put(SqlImplementationRepository(connection), implementation)


# --------------------------------------------------------------------------- workflows (E6.3c-1)
from .application import workflows as _workflows  # noqa: E402
from .domain.workflow import (  # noqa: E402
    ENRICH_ACTIONS, ENRICH_TARGETS, SOURCE_TYPES, TestWorkflow, enrichment_problems, slugify_alias)
from .infrastructure.persistence.workflow_repository import SqlWorkflowRepository  # noqa: E402

__all__ += [
    'put_workflow',
    'TestWorkflow', 'ENRICH_TARGETS', 'ENRICH_ACTIONS',
    'SOURCE_TYPES', 'enrichment_problems', 'slugify_alias', 'get_workflow', 'list_workflows', 'workflows_of',
    'create_workflow', 'update_workflow', 'delete_workflow', 'release_workflows', 'delete_workflows_for_project',
    
]


def get_workflow(connection: Connection, workflow_id: str) -> TestWorkflow | None:
    return SqlWorkflowRepository(connection).get(workflow_id)


def list_workflows(connection: Connection, project_id: str) -> list[TestWorkflow]:
    """Newest first."""
    return SqlWorkflowRepository(connection).list(project_id)


def workflows_of(connection: Connection, specification_id: str) -> list[TestWorkflow]:
    return SqlWorkflowRepository(connection).for_specification(specification_id)


def create_workflow(connection: Connection, **fields) -> TestWorkflow:
    return _workflows.create(SqlWorkflowRepository(connection), **fields)


def update_workflow(connection: Connection, workflow_id: str, **fields):
    return _workflows.update(SqlWorkflowRepository(connection), workflow_id, **fields)


copied_workflow = _workflows.copied
workflow_copy_title = _workflows.copy_title
frozen_workflow = _workflows.frozen


def delete_workflow(connection: Connection, workflow_id: str) -> TestWorkflow:
    return _workflows.delete(SqlWorkflowRepository(connection), workflow_id)


def release_workflows(connection: Connection, specification_id: str, **fields) -> list[TestWorkflow]:
    return _workflows.release_specification(SqlWorkflowRepository(connection), specification_id, **fields)


def delete_workflows_for_project(connection: Connection, project_id: str) -> list[TestWorkflow]:
    return _workflows.delete_for_project(SqlWorkflowRepository(connection), project_id)


def put_workflow(connection: Connection, workflow: TestWorkflow) -> TestWorkflow:
    return _workflows.put(SqlWorkflowRepository(connection), workflow)


from .application.authoring import (  # noqa: E402
    json_paths, sample_request_for_operation, snapshot_assertions, suggest_volatile_paths)

__all__ += ['sample_request_for_operation', 'json_paths', 'snapshot_assertions', 'suggest_volatile_paths']


from .application.case_view import case_of, data_of as implementation_data  # noqa: E402

__all__ += ['case_of', 'implementation_data']


# --------------------------------------------------------------------------- ltw.spec/1, the agents' protocol (CR-3)
from .application import spec_protocol as _spec_protocol  # noqa: E402

__all__ += ['SPEC_FORMAT', 'SPEC_SCHEMA', 'validate_spec', 'spec_digest', 'spec_default_environment']
SPEC_FORMAT = _spec_protocol.FORMAT
SPEC_SCHEMA = _spec_protocol.SCHEMA
validate_spec = _spec_protocol.validate
spec_digest = _spec_protocol.digest
spec_default_environment = _spec_protocol.default_environment


# --------------------------------------------------------------------------- an ltw.spec/1 written by the AI model (CR-3)
from .application import spec_generation as _spec_generation  # noqa: E402

__all__ += ['spec_generation_messages', 'spec_repair_prompt']
spec_generation_messages = _spec_generation.messages
spec_repair_prompt = _spec_generation.repair_prompt


# --------------------------------------------------------------------------- checks proposed by the AI model (AI-5)
from .application import rule_proposal as _rule_proposal  # noqa: E402

__all__ += ['rule_proposal_messages', 'read_rule_proposals']
rule_proposal_messages = _rule_proposal.messages
read_rule_proposals = _rule_proposal.read_proposals
from .application import case_proposal as _case_proposal  # noqa: E402

__all__ += ['case_proposal_messages', 'read_case_proposals', 'declared_statuses']
case_proposal_messages = _case_proposal.messages
read_case_proposals = _case_proposal.read_cases
declared_statuses = _case_proposal.declared_statuses


# --------------------------------------------------------------------------- from a specification (CR-9)
from .application import from_specification  # noqa: E402,F401
from .domain.step_proof import REQUEST_KEYS, is_proven, proof  # noqa: E402

__all__ += ['from_specification', 'REQUEST_KEYS', 'is_proven', 'proof']


# --------------------------------------------------------------------------- attachments (WB-5b)
from .domain.attachment import MB, Attachment, too_big  # noqa: E402
from .infrastructure.persistence.attachment_repository import SqlAttachmentRepository  # noqa: E402

__all__ += ['Attachment', 'MB', 'too_big', 'add_attachment', 'get_attachment', 'list_attachments',
            'delete_attachments_for_project']


def add_attachment(connection: Connection, attachment: Attachment) -> Attachment:
    SqlAttachmentRepository(connection).add(attachment)
    return attachment


def get_attachment(connection: Connection, attachment_id: str) -> Attachment | None:
    return SqlAttachmentRepository(connection).get(attachment_id)


def list_attachments(connection: Connection, project_id: str) -> list[Attachment]:
    return SqlAttachmentRepository(connection).list(project_id)


def delete_attachments_for_project(connection: Connection, project_id: str) -> int:
    return SqlAttachmentRepository(connection).delete_for_project(project_id)
from .application import bench_agent as _bench_agent  # noqa: E402

__all__ += ['bench_agent']
bench_agent = _bench_agent
