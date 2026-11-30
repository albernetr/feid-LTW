"""How one suite or one executable test has done over time (CR-14), as data. As a file: `reports`."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.execution import api as execution
from feid_quality.modules.materialization import api as materialization
from feid_quality.modules.representation import api as representation
from feid_quality.modules.test_design import api as test_design
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

reports = representation.health_report
DAYS = 14


class HealthReports:
    """How the suites and tests of a project have done; its history is read once."""

    def __init__(self, ctx: CapabilityContext) -> None:
        self._ctx = ctx
        self._runs: list | None = None
        self._executions: list | None = None

    def report(self, kind: str, target_id: str, days: int = DAYS, document=None) -> dict:
        """`document`: the output document that says which sections it has."""
        figures = (self._suite if kind == 'suite' else self._case)(target_id, days)
        return reports.report(figures, list(document.body) if document else None, document.name if document else '')

    def _suite(self, suite_id: str, days: int) -> dict:
        connection, project_id = self._ctx.connection, self._ctx.project_id
        found = test_design.get_suite(connection, suite_id)
        if found is None or found.project_id != project_id:
            raise NotFound('Suite inexistente', suite_id=suite_id)
        members = []
        for member in sorted(found.members, key=lambda m: m.position):
            flow = member.member_type.value == 'WORKFLOW'
            record = (materialization.get_workflow if flow else materialization.get_implementation)(connection, member.member_id)
            members.append({'type': 'flow' if flow else 'case', 'id': member.member_id, 'name': record.title if record else ''})
        if self._runs is None:
            self._runs = execution.list_runs(connection, project_id)
        return execution.health_report.of_suite({'id': found.id, 'name': found.title}, members, self._runs, days=days,
                                                now=utc_now())

    def _case(self, implementation_id: str, days: int) -> dict:
        connection, project_id = self._ctx.connection, self._ctx.project_id
        found = materialization.get_implementation(connection, implementation_id)
        if found is None or found.project_id != project_id:
            raise NotFound('Caso inexistente', implementation_id=implementation_id)
        case = materialization.case_of(materialization.implementation_data(found))
        request = f'{case.get("method") or ""} {case.get("path") or ""}'.strip() if case.get('type') != 'ui' else ''
        if self._executions is None:
            self._executions = execution.list_executions(connection, project_id)
        return execution.health_report.of_case({'id': found.id, 'name': found.title, 'request': request}, self._executions,
                                               days=days, now=utc_now())


class ReportInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['suite', 'case']
    target_id: str = Field(..., max_length=36, description='La suite o el caso ejecutable')
    days: int = Field(DAYS, ge=1, le=365)
    document_key: str | None = Field(None, max_length=128, description='El documento que dice qué secciones lleva')


class ReportOutput(BaseModel):
    data: dict = Field(description='ltw.suite_group_report/1 o ltw.case_report/1')


def _get(ctx: CapabilityContext, data: ReportInput) -> ReportOutput:
    document = representation.get_document(ctx.connection, ctx.project_id, data.document_key) if data.document_key else None
    return ReportOutput(data=HealthReports(ctx).report(data.kind, data.target_id, data.days, document))


CAPABILITIES = [
    Capability('representation.health_reports.get', 'Cómo le ha ido a una suite o a un caso ejecutable, como datos.',
               EffectClass.READ, ReportInput, ReportOutput, _get, requires_project=True),
]
