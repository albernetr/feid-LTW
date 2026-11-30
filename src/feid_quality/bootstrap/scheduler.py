"""What the scheduler process needs besides the capabilities: the lock of the installation and a look, without
auditing it, at whether any schedule is due."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from feid_quality.modules.execution import api as execution
from feid_quality.platform.persistence.schema import utc_now

from .runtime import Runtime


def scheduler_lock(folder: Path) -> execution.SchedulerLock:
    return execution.SchedulerLock(Path(folder))


def any_due(runtime: Runtime) -> Callable[[], bool]:
    def look() -> bool:
        with runtime.engine.connect() as connection:
            return any(s.is_due(utc_now()) for s in execution.list_schedules(connection))
    return look
