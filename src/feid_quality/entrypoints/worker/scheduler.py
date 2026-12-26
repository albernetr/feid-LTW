"""The scheduler (CR-17): the process that runs what is due, one per installation. It takes one schedule at a time
(`execution.scheduler.take`), runs its flow as the scheduler and leaves said what came of it. Whoever starts it hands in
how to call a capability, the lock of the installation and a cheap look at whether anything is due (so waiting does not
fill the audit)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Protocol

from .runs import run_to_end

INTERVAL_S, HEARTBEAT_S = 30, 15
OUTCOMES = {'PASSED': 'Pasó', 'FAILED': 'Falló', 'ERROR': 'Error', 'CANCELLED': 'Cancelada', 'SKIPPED': 'Omitida'}
Invoke = Callable[..., dict]
_log = logging.getLogger(__name__)


class Lock(Protocol):
    def acquire(self) -> object: ...
    def heartbeat(self) -> None: ...
    def release(self) -> None: ...


def run_due(invoke: Invoke, *, grace_seconds: int = 120) -> list[dict]:
    """Runs everything due now, one after another. Answers the runs that finished."""
    finished = []
    while True:
        taken = invoke('execution.scheduler.take', {'grace_seconds': grace_seconds}, project_id=None)['taken']
        if taken is None:
            return finished
        if not taken['run']:
            continue
        try:
            run = run_to_end(invoke, 'WORKFLOW', taken['workflow_id'], project_id=taken['project_id'], trigger='SCHEDULED')
            finished.append(run)
            outcome = f'ejecutada: {OUTCOMES.get(run.get("outcome"), "sin resultado")}'
        except Exception as exc:   # one that cannot run never stops the others
            _log.exception('schedule %s could not run', taken['schedule_id'])
            outcome = f'no se pudo ejecutar: {exc}'
        invoke('execution.scheduler.report', {'schedule_id': taken['schedule_id'], 'outcome': outcome[:2000]}, project_id=None)


def serve(invoke: Invoke, lock: Lock, any_due: Callable[[], bool], *, interval: float = INTERVAL_S,
          should_stop: Callable[[], bool] = lambda: False) -> None:
    """Until it is told to stop, with the lock already held: it keeps beating while a long flow runs, and is let go."""
    done = threading.Event()

    def beat():
        while not done.wait(HEARTBEAT_S):
            lock.heartbeat()
    threading.Thread(target=beat, name='ltw-scheduler-heartbeat', daemon=True).start()
    _log.info('scheduler started')
    try:
        while not should_stop():
            try:
                if any_due():
                    run_due(invoke, grace_seconds=max(120, int(interval * 2)))
            except Exception:   # a hiccup of the database: it is looked at again in the next turn
                _log.exception('the scheduler could not look at what is due')
            time.sleep(interval)
    finally:
        done.set()
        lock.release()
        _log.info('scheduler stopped')
