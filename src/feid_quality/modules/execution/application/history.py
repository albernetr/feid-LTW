"""The execution history (CR-21): its entries —an execution, or the finished run of a flow or a suite— to look through
them, and its retention. Entries are read without their steps or evidence, which are only needed to open one."""
from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Protocol

from feid_quality.shared_kernel.errors import InvalidValue

from ..domain.execution import ExecutionStatus, Outcome

KINDS = ('api', 'ui', 'suite', 'suite_group', 'capture')
CAPTURES = ('screenshot', 'video')
DAYS_MAX = 3650
STILL_GOING = dt.timedelta(days=1)   # a run that never finished is left alone this long: it may be going on


@dataclasses.dataclass(frozen=True)
class Entry:
    id: str
    project_id: str
    kind: str                     # api, ui, suite (a flow), suite_group (a suite), screenshot, video
    name: str
    outcome: Outcome | None
    started_at: dt.datetime
    executed_by: str | None
    http_status: int | None = None
    duration_ms: float | None = None
    error: str = ''
    parts: int | None = None      # how many steps or members a flow or a suite ran
    workflow: str = ''            # the flow an execution was a step of


@dataclasses.dataclass(frozen=True)
class RunHeader:
    id: str
    project_id: str
    parent_run_id: str | None
    started_at: dt.datetime
    execution_status: ExecutionStatus


@dataclasses.dataclass(frozen=True)
class Retention:
    older_than_days: int
    keep_at_most: int             # of each project

    def __post_init__(self) -> None:
        if not 0 <= self.older_than_days <= DAYS_MAX:
            raise InvalidValue(f'Los días a conservar van de 0 a {DAYS_MAX}')
        if self.keep_at_most < 0:
            raise InvalidValue('Cuántas conservar como máximo no puede ser negativo')


@dataclasses.dataclass(frozen=True)
class Purge:
    """What a retention removes: whole runs, with everything inside them."""
    project_id: str
    entries: int
    execution_ids: tuple[str, ...]
    run_ids: tuple[str, ...]
    files: tuple[str, ...]        # inside the evidence folder
    kept: int                     # entries it spares because an open defect was detected in them


class HistoryRepository(Protocol):
    def entries(self, project_id: str | None) -> list[Entry]: ...
    def run_headers(self, project_id: str | None) -> list[RunHeader]: ...
    def runs_of(self, execution_ids: set[str]) -> set[str]: ...
    def executions_of(self, run_ids: list[str]) -> list[str]: ...
    def evidence_of(self, execution_ids: list[str]) -> list[str]: ...
    def delete_runs(self, run_ids: list[str], execution_ids: list[str]) -> None: ...


def find(repository: HistoryRepository, project_id: str | None, *, outcome: Outcome | None = None,
         kind: str | None = None, text: str = '', oldest_first: bool = False, offset: int = 0,
         limit: int = 50) -> tuple[list[Entry], int, int]:
    """(that page, how many match, how many there are) of the project's history, or of every project's."""
    every = repository.entries(project_id)
    kinds = CAPTURES if kind == 'capture' else (kind,)
    wanted = text.strip().casefold()
    found = [e for e in every if (outcome is None or e.outcome is outcome) and (not kind or e.kind in kinds)
             and wanted in e.name.casefold()]
    found.sort(key=lambda e: (e.started_at, e.id), reverse=not oldest_first)
    return found[offset:offset + limit], len(found), len(every)


def plan_purge(repository: HistoryRepository, retention: Retention, project_id: str | None, *, now: dt.datetime,
               protected_executions: set[str]) -> list[Purge]:
    """What the retention would remove of each project: the runs older than that, and the ones beyond the newest it
    keeps. A run an open defect was detected in stays, and so does one that may still be going on."""
    headers = repository.run_headers(project_id)
    parents = {h.id: h.parent_run_id for h in headers}

    def top(run_id: str) -> str:
        while parents.get(run_id):
            run_id = parents[run_id]
        return run_id
    protected = {top(r) for r in repository.runs_of(protected_executions)}
    cutoff = now - dt.timedelta(days=retention.older_than_days)
    inside: dict[str, list[str]] = {}
    for h in headers:
        inside.setdefault(top(h.id), []).append(h.id)
    purges = []
    for owner in dict.fromkeys(h.project_id for h in headers):
        tops = sorted((h for h in headers if h.project_id == owner and not h.parent_run_id
                       and (h.execution_status is ExecutionStatus.FINISHED or h.started_at < now - STILL_GOING)),
                      key=lambda h: h.started_at, reverse=True)
        going = [h for n, h in enumerate(tops) if n >= retention.keep_at_most or h.started_at < cutoff]
        chosen = [h.id for h in going if h.id not in protected]
        if not chosen and len(chosen) == len(going):
            continue
        run_ids = [r for t in chosen for r in inside[t]]
        execution_ids = repository.executions_of(run_ids)
        views = [f'{i}-view.html' for i in dict.fromkeys([*execution_ids, *run_ids])]   # the evidence opened in a tab
        purges.append(Purge(project_id=owner, entries=len(chosen), execution_ids=tuple(execution_ids),
                            run_ids=tuple(run_ids), files=(*repository.evidence_of(execution_ids), *views),
                            kept=len(going) - len(chosen)))
    return purges


def purge(repository: HistoryRepository, planned: list[Purge]) -> None:
    for p in planned:
        repository.delete_runs(list(p.run_ids), list(p.execution_ids))
