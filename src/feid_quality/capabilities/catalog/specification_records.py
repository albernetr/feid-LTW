"""Requirements and test specifications as flat records, with what automates each specification and how it did last
time (CR-8): what the coverage of a requirement, its reports and its exports read."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.requirements import api as requirements
from feid_quality.modules.test_design import api as test_design
from feid_quality.modules.traceability import api as traceability
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability
from .history import user_name

REQUIREMENT = ArtifactType.REQUIREMENT.value
SPECIFICATION = ArtifactType.TEST_SPECIFICATION.value
CRITERION = ArtifactType.ACCEPTANCE_CRITERION.value
DEPENDS_ON, VERIFIES = traceability.LinkType.DEPENDS_ON, traceability.LinkType.VERIFIES
DECISIVE = (execution.Outcome.PASSED, execution.Outcome.FAILED, execution.Outcome.ERROR)


def requirement_record(connection, found: requirements.Requirement) -> dict:
    depends_on = [l.target_id for l in traceability.outgoing_links(connection, REQUIREMENT, found.id, DEPENDS_ON)]
    record = requirements.requirement_record(requirements.requirement_record_data(found, depends_on))
    others = [requirements.get_requirement(connection, i) for i in depends_on]
    return {**record, 'dependency_titles': [r.title for r in others if r],
            'assigned_to_name': user_name(connection, record['assigned_to'])}


def latest_decisive(found) -> dict:
    """{target: its last finished run that says something} of (target, run or execution) pairs."""
    last: dict = {}
    for target, entry in found:
        if target and entry.outcome in DECISIVE and entry.execution_status is execution.ExecutionStatus.FINISHED:
            known = last.get(target)
            if known is None or entry.started_at > known.started_at:
                last[target] = entry
    return last


def runs_of(connection, project_id: str, target_type: execution.TargetType) -> list:
    """(target, run) of every run of a flow (or of a suite) of the project."""
    return [(r.target_id, r) for r in execution.list_runs(connection, project_id) if r.target_type is target_type]


def last_run_data(found) -> dict | None:
    return {'id': found.id, 'status': found.outcome.value.lower(),
            'started_at': found.started_at.isoformat()} if found else None


class Specifications:
    """The specifications of a project with how they are automated, read once."""

    def __init__(self, connection, project_id: str) -> None:
        self._connection = connection
        self.found = test_design.list_specifications(connection, project_id)
        self._implementing: dict[str, list] = {}
        for i in materialization.list_implementations(connection, project_id):
            if i.specification_id:
                self._implementing.setdefault(i.specification_id, []).append(i)
        self._workflows: dict[str, object] = {}
        for w in materialization.list_workflows(connection, project_id):   # newest first: the newest stays
            if w.specification_id:
                self._workflows.setdefault(w.specification_id, w)
        executions = [(e.implementation_id, e) for e in execution.list_executions(connection, project_id)]
        self._last = latest_decisive(runs_of(connection, project_id, execution.TargetType.WORKFLOW) + executions)

    def _linked(self, specification_id: str) -> str | None:
        """The standalone test that implements it (the oldest)."""
        standalone = [i for i in self._implementing.get(specification_id, []) if not materialization.is_own(i)]
        return min(standalone, key=lambda i: i.created_at).id if standalone else None

    def record(self, found: test_design.TestSpecification) -> dict:
        links = traceability.outgoing_links(self._connection, SPECIFICATION, found.id, VERIFIES)
        own = next((i for i in self._implementing.get(found.id, []) if materialization.is_own(i)), None)
        how = test_design.specification_how({'steps': [s.snapshot() for s in own.steps]} if own else None,
                                            self._linked(found.id))
        return test_design.specification_record(test_design.specification_record_data(
            found, next((l.target_id for l in links if l.target_type == REQUIREMENT), None),
            [l.target_id for l in links if l.target_type == CRITERION]), how)

    def automation(self, specification_id: str) -> tuple[bool, dict | None]:
        """Whether something runs it — a test linked to it or else the flow made from its steps — and the last
        decisive run of that."""
        target = self._linked(specification_id)
        if target is None:
            workflow = self._workflows.get(specification_id)
            target = workflow.id if workflow else None
        if target is None:
            return False, None
        return True, last_run_data(self._last.get(target))

    def row(self, found: test_design.TestSpecification) -> dict:
        automated, last_run = self.automation(found.id)
        return {'spec': self.record(found), 'last_run': last_run, 'automated': automated}

    def verifying(self, requirement_id: str) -> list[dict]:
        """The rows of the specifications that verify a requirement, newest first."""
        sources = {l.source_id for l in traceability.incoming_links(self._connection, REQUIREMENT, requirement_id,
                                                                   VERIFIES)}
        return [self.row(s) for s in sorted(self.found, key=lambda s: s.created_at, reverse=True) if s.id in sources]


def met_criteria(rows: list[dict]) -> set[str]:
    """The criteria that are met: what verifies each of them ran and all of it passed."""
    passed: dict[str, bool] = {}
    for row in rows:
        ok = (row['last_run'] or {}).get('status') == 'passed'
        for criterion_id in row['spec']['criteria_ids']:
            passed[criterion_id] = passed.get(criterion_id, True) and ok
    return {criterion_id for criterion_id, ok in passed.items() if ok}


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class CoverageInput(_Input):
    requirement_id: str | None = Field(None, max_length=36, description='Solo los que verifican ese requisito')
    specification_id: str | None = Field(None, max_length=36, description='Solo ese caso de prueba')


class CoverageRow(BaseModel):
    spec: dict = Field(description='El caso de prueba')
    automated: bool
    last_run: dict | None = Field(description='{id, status, started_at} de lo que lo automatiza')


class CoverageOutput(BaseModel):
    rows: list[CoverageRow]
    total: int
    automated: int
    passing: int
    met_criteria: list[str] = Field(description='Los criterios que cumplen: lo que los verifica corrió y todo pasó')


def _coverage(ctx: CapabilityContext, data: CoverageInput) -> CoverageOutput:
    specifications = Specifications(ctx.connection, ctx.project_id)
    if data.requirement_id:
        requirement = requirements.get_requirement(ctx.connection, data.requirement_id)
        if requirement is None or requirement.project_id != ctx.project_id:
            raise NotFound('Requisito inexistente', requirement_id=data.requirement_id)
        rows = specifications.verifying(requirement.id)
    else:
        rows = [specifications.row(s) for s in specifications.found]
    if data.specification_id:
        rows = [r for r in rows if r['spec']['id'] == data.specification_id]
        if not rows:
            raise NotFound('Caso de prueba inexistente', specification_id=data.specification_id)
    return CoverageOutput(rows=rows, total=len(rows), automated=sum(1 for r in rows if r['automated']),
                          passing=sum(1 for r in rows if r['last_run'] and r['last_run']['status'] == 'passed'),
                          met_criteria=sorted(met_criteria(rows)))


CAPABILITIES = [
    Capability('test_design.specifications.coverage', 'Los casos de prueba (todos, los de un requisito o uno) con lo '
               'que los automatiza y cómo le fue la última vez.', EffectClass.READ, CoverageInput, CoverageOutput,
               _coverage, requires_project=True),
]
