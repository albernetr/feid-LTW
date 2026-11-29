"""The runs started from this app, driven to their end in the background (CR-3): one thread takes the runs in
course and advances each one step at a time (`execution.runs.advance`), in turns, so a long suite does not hold
another person's flow. Whoever started a run can follow it (`progress`) and ask to stop it (`cancel`): the step in
course finishes and the rest is closed as cancelled (`execution.runs.cancel`).

The calls come already bound to the person who started the run (a thread has no browser session); the worker
only decides when to make them. What it remembers lives in memory: a run in course when the app stops stays
RUNNING in the history, and `execution.runs.cancel` closes it."""
from __future__ import annotations

import dataclasses
import logging
import threading
from collections import deque
from typing import Callable

Call = Callable[[], dict]
_log = logging.getLogger(__name__)


@dataclasses.dataclass
class Progress:
    """What the person sees of a run: its last state as the capabilities answered it."""
    run: dict
    done: bool = False
    entries: list[dict] = dataclasses.field(default_factory=list)   # every step or member finished, in order
    error: str | None = None
    cancel_requested: bool = False


@dataclasses.dataclass
class _Driven:
    run_id: str
    advance: Call
    cancel: Call
    progress: Progress


class RunWorker:
    def __init__(self) -> None:
        self._lock = threading.Condition()
        self._queue: deque[_Driven] = deque()
        self._runs: dict[str, _Driven] = {}
        self._thread: threading.Thread | None = None

    def drive(self, started: dict, advance: Call, cancel: Call) -> Progress:
        """`started`: what `execution.runs.start` answered; `advance` / `cancel`: those capabilities for this run."""
        progress = Progress(run=started['run'], done=started['done'])
        driven = _Driven(started['run']['id'], advance, cancel, progress)
        with self._lock:
            self._runs[driven.run_id] = driven
            if not progress.done:
                self._queue.append(driven)
                self._ensure_thread()
                self._lock.notify()
        return progress

    def progress(self, run_id: str) -> Progress | None:
        with self._lock:
            driven = self._runs.get(run_id)
            return dataclasses.replace(driven.progress, entries=list(driven.progress.entries)) if driven else None

    def cancel(self, run_id: str) -> None:
        with self._lock:
            driven = self._runs.get(run_id)
            if driven is not None and not driven.progress.done:
                driven.progress.cancel_requested = True

    def forget(self, run_id: str) -> None:
        """The person no longer follows a finished run."""
        with self._lock:
            driven = self._runs.get(run_id)
            if driven is not None and driven.progress.done:
                del self._runs[run_id]

    # ------------------------------------------------------------------ the thread

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name='ltw-runs', daemon=True)
            self._thread.start()

    def _loop(self) -> None:
        while True:
            with self._lock:
                while not self._queue:
                    self._lock.wait()
                driven = self._queue.popleft()
                stop = driven.progress.cancel_requested
            try:
                out = (driven.cancel if stop else driven.advance)()
            except Exception as exc:   # a step that cannot go on: the run is closed, not left hanging
                _log.exception('run %s stopped', driven.run_id)
                out = self._close(driven, exc)
            with self._lock:
                driven.progress.run = out.get('run', driven.progress.run)
                driven.progress.entries.extend(out.get('progress') or [])
                driven.progress.done = bool(out.get('done', True))
                if not driven.progress.done:
                    self._queue.append(driven)

    def _close(self, driven: _Driven, exc: Exception) -> dict:
        driven.progress.error = str(exc) or type(exc).__name__
        try:
            return driven.cancel()
        except Exception:
            _log.exception('run %s could not be closed', driven.run_id)
            return {'done': True}


runs = RunWorker()


def run_to_end(invoke: Callable[..., dict], target_type: str, target_id: str, *, project_id: str,
               trigger: str = 'MANUAL', only_aliases: list[str] | None = None) -> dict:
    """A run from start to end in the calling thread, for whoever runs without a person watching (the scheduler,
    an agent). `invoke(capability_id, payload, project_id=)` runs a capability as that actor. Answers the
    finished run (RunModel)."""
    payload = {'target_type': target_type, 'target_id': target_id, 'trigger': trigger}
    if only_aliases is not None:
        payload['only_aliases'] = list(only_aliases)
    out = invoke('execution.runs.start', payload, project_id=project_id)
    ref = {'run_id': out['run']['id']}
    while not out['done']:
        out = invoke('execution.runs.advance', ref, project_id=project_id)
    return out['run']
