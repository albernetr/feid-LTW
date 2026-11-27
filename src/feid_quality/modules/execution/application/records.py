"""Keeping what was executed: runs and executions as the engine (or the v1 orchestration around it) reports them.

An execution always belongs to a run. A standalone execution (one implementation run by hand, by the agent or
from the workbench) has its own run of target IMPLEMENTATION with the same id; an execution inside a flow points to
the flow's run, which may be recorded after its executions (it is created RUNNING and completed later)."""
from __future__ import annotations

import dataclasses

from feid_quality.shared_kernel.errors import InvalidValue, NotFound

from ..domain.execution import ExecutionStatus, RunTrigger, TargetType, TestExecution, TestRun


def _check(execution: TestExecution) -> None:
    if execution.execution_status is ExecutionStatus.FINISHED and execution.outcome is None:
        raise InvalidValue('Una ejecución terminada necesita su resultado')


def record_run(repository, run: TestRun) -> TestRun:
    current = repository.get_run(run.id)
    if current is not None and current.project_id != run.project_id:
        raise InvalidValue('Una corrida no cambia de proyecto')
    if run.parent_run_id:
        parent = repository.get_run(run.parent_run_id)
        if parent is None:
            raise NotFound('La corrida que la contiene no existe', run_id=run.parent_run_id)
        if parent.project_id != run.project_id:
            raise InvalidValue('Una corrida solo puede estar dentro de otra del mismo proyecto')
    repository.save_run(run)
    return run


def record_execution(repository, execution: TestExecution,
                     run: TestRun | None = None) -> TestExecution:
    """Saves the execution (replacing a previous record with the same id). `run` is recorded first when given;
    otherwise the execution's run must already exist."""
    _check(execution)
    if run is not None:
        if run.id != execution.run_id:
            raise InvalidValue('La ejecución apunta a otra corrida')
        record_run(repository, run)
    parent = repository.get_run(execution.run_id)
    if parent is None:
        raise NotFound('Corrida inexistente', run_id=execution.run_id)
    if parent.project_id != execution.project_id:
        raise InvalidValue('La ejecución y su corrida son de proyectos distintos')
    current = repository.get_execution(execution.id)
    if current is not None and current.project_id != execution.project_id:
        raise InvalidValue('Una ejecución no cambia de proyecto')
    repository.save_execution(execution)
    return execution


def delete_execution(repository, execution_id: str) -> TestExecution:
    """Removes it from the history; its own run (a standalone execution) goes with it."""
    found = repository.get_execution(execution_id)
    if found is None:
        raise NotFound('Ejecución inexistente', execution_id=execution_id)
    repository.delete_execution(found.id)
    run = repository.get_run(found.run_id)
    if run is not None and run.id == found.id and run.target_type in (TargetType.IMPLEMENTATION, TargetType.CAPTURE):
        repository.delete_run(run.id)
    return found


def delete_run(repository, run_id: str) -> TestRun:
    found = repository.get_run(run_id)
    if found is None:
        raise NotFound('Corrida inexistente', run_id=run_id)
    repository.delete_run(found.id)
    return found


def standalone_run(execution: TestExecution, trigger: RunTrigger, **fields) -> TestRun:
    """The run of an execution that stands on its own: same id, same project, same moment."""
    target = TargetType.CAPTURE if execution.implementation_id is None and not execution.steps \
        else TargetType.IMPLEMENTATION
    values = dict(id=execution.id, project_id=execution.project_id, trigger=trigger, target_type=target,
                  target_id=execution.implementation_id, environment_id=execution.environment_id,
                  requested_by=execution.executed_by, execution_status=execution.execution_status,
                  outcome=execution.outcome, started_at=execution.started_at, finished_at=execution.finished_at,
                  duration_ms=execution.duration_ms, correlation_id=execution.id)
    values.update(fields)
    return TestRun(**values)


def with_run(execution: TestExecution, run_id: str) -> TestExecution:
    return dataclasses.replace(execution, run_id=run_id)
