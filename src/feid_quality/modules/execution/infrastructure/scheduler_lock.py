"""One scheduler per data folder: a lock file with a heartbeat, so a lock left by a dead process heals itself."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

STALE_AFTER = 120


class SchedulerLockError(RuntimeError):
    pass


class SchedulerLock:
    STALE_AFTER = STALE_AFTER

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.path = self.folder / 'scheduler.lock'
        self.held = False

    def _payload(self) -> str:
        return json.dumps({'pid': os.getpid(), 'heartbeat': time.time()})

    def acquire(self) -> 'SchedulerLock':
        self.folder.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, self._payload().encode())
                finally:
                    os.close(fd)
                self.held = True
                return self
            except FileExistsError:
                try:
                    age = time.time() - float(json.loads(self.path.read_text()).get('heartbeat', 0))
                except (ValueError, OSError):
                    age = self.STALE_AFTER + 1
                if age <= self.STALE_AFTER:
                    raise SchedulerLockError('Ya hay otro scheduler activo para este workspace.')
                try:
                    self.path.unlink()
                except OSError:
                    raise SchedulerLockError('No se pudo recuperar un bloqueo antiguo.')
        raise SchedulerLockError('No se pudo adquirir el bloqueo del scheduler.')

    def heartbeat(self) -> None:
        if self.held:
            self.path.write_text(self._payload())

    def release(self) -> None:
        if self.held:
            try:
                self.path.unlink()
            except OSError:
                pass
            self.held = False


def scheduler_active(folder: Path) -> bool:
    """True when a live scheduler holds the lock of that folder."""
    try:
        heartbeat = float(json.loads((Path(folder) / 'scheduler.lock').read_text()).get('heartbeat', 0))
    except (ValueError, OSError):
        return False
    return time.time() - heartbeat <= STALE_AFTER
