"""What was executed and what came out of it (domain-model.md, `execution`).

- `TestRun`: one requested or scheduled execution of a target (an implementation, a flow, a suite). A run of a
  suite contains the runs of its flows (`parent_run_id`).
- `TestExecution`: one implementation executed inside a run, with the exact configuration it ran with, its
  steps, its evaluations and its evidence. Immutable once finished, except for annotations a person adds later
  (a semantic verdict).

Each axis has its own field: `execution_status` says whether it is still going, `outcome` what it found."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

__all__ = ['RunTrigger', 'TargetType', 'ExecutionStatus', 'Outcome', 'EvaluationKind', 'EvidenceKind',
           'StepExecution', 'Evaluation', 'Evidence', 'TestExecution', 'TestRun']


class RunTrigger(str, enum.Enum):
    MANUAL = 'MANUAL'
    SCHEDULED = 'SCHEDULED'
    API = 'API'
    AGENT = 'AGENT'
    RETEST = 'RETEST'


class TargetType(str, enum.Enum):
    IMPLEMENTATION = 'IMPLEMENTATION'
    WORKFLOW = 'WORKFLOW'        # a v1 «Flujo»
    SUITE = 'SUITE'              # a v1 «Suite» (group of flows and cases)
    PLAN = 'PLAN'
    SELECTION = 'SELECTION'
    CAPTURE = 'CAPTURE'          # evidence a person captured by hand (screenshot, screen recording)


class ExecutionStatus(str, enum.Enum):
    PENDING = 'PENDING'
    RUNNING = 'RUNNING'
    FINISHED = 'FINISHED'


class Outcome(str, enum.Enum):
    PASSED = 'PASSED'
    FAILED = 'FAILED'
    ERROR = 'ERROR'            # it could not be carried out (unresolved variable, network, broken setup)
    SKIPPED = 'SKIPPED'
    CANCELLED = 'CANCELLED'


class EvaluationKind(str, enum.Enum):
    DETERMINISTIC = 'DETERMINISTIC'
    SEMANTIC = 'SEMANTIC'


class EvidenceKind(str, enum.Enum):
    SCREENSHOT = 'SCREENSHOT'
    TRACE = 'TRACE'
    VIDEO = 'VIDEO'
    HTTP_EXCHANGE = 'HTTP_EXCHANGE'
    LOG = 'LOG'
    FILE = 'FILE'


@dataclasses.dataclass(frozen=True)
class StepExecution:
    id: str
    position: int
    outcome: Outcome | None = None
    implementation_step_id: str | None = None
    request: dict | None = None
    response: dict | None = None
    extracted: dict = dataclasses.field(default_factory=dict)
    duration_ms: float | None = None
    attributes: dict = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True)
class Evaluation:
    id: str
    position: int
    rule: dict
    passed: bool
    actual: object = None
    kind: EvaluationKind = EvaluationKind.DETERMINISTIC
    step_position: int | None = None
    message: str = ''
    evaluator: str | None = None         # model profile, for a semantic evaluation


@dataclasses.dataclass(frozen=True)
class Evidence:
    id: str
    kind: EvidenceKind
    storage_path: str                     # relative to the evidence folder
    media_type: str
    step_position: int | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    created_at: dt.datetime | None = None


@dataclasses.dataclass(frozen=True)
class TestExecution:
    __test__ = False   # not a pytest class

    id: str
    run_id: str
    project_id: str
    execution_status: ExecutionStatus
    outcome: Outcome | None
    started_at: dt.datetime
    implementation_id: str | None = None   # none for a hand capture, and for a request the v1 explorer tries
    implementation_version: int | None = None
    specification_id: str | None = None
    specification_version: int | None = None
    environment_id: str | None = None
    executed_by: str | None = None         # unknown for part of the v1 history
    position: int | None = None            # order inside its run
    effective_configuration: dict = dataclasses.field(default_factory=dict)
    error_message: str = ''
    metrics: dict = dataclasses.field(default_factory=dict)
    attributes: dict = dataclasses.field(default_factory=dict)
    finished_at: dt.datetime | None = None
    duration_ms: float | None = None
    steps: tuple[StepExecution, ...] = ()
    evaluations: tuple[Evaluation, ...] = ()
    evidence: tuple[Evidence, ...] = ()


@dataclasses.dataclass(frozen=True)
class TestRun:
    __test__ = False

    id: str
    project_id: str
    trigger: RunTrigger
    target_type: TargetType
    execution_status: ExecutionStatus
    started_at: dt.datetime
    correlation_id: str
    target_id: str | None = None
    parent_run_id: str | None = None
    requested_by: str | None = None
    environment_id: str | None = None
    outcome: Outcome | None = None
    summary: dict = dataclasses.field(default_factory=dict)
    attributes: dict = dataclasses.field(default_factory=dict)
    finished_at: dt.datetime | None = None
    duration_ms: float | None = None
