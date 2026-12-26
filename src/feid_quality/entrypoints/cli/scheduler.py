"""The scheduler from the command line (CR-17): `python run.py --scheduler`. Exit code 1 when another one is already
serving this installation."""
from __future__ import annotations

import sys
from typing import Callable

from feid_quality.entrypoints.worker.scheduler import Invoke, Lock, serve


def main(invoke: Invoke, lock: Lock, any_due: Callable[[], bool]) -> int:
    try:
        lock.acquire()
    except RuntimeError as exc:   # another one holds it
        print(exc, file=sys.stderr)
        return 1
    print('Programador activo. Ciérralo con Ctrl+C.', flush=True)
    try:
        serve(invoke, lock, any_due)
    except KeyboardInterrupt:
        pass
    return 0
