"""An installation that leaves no trace: a database and a folder of its own, gone when it is done with."""
from __future__ import annotations

import contextlib
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

from .runtime import Runtime, build_runtime, default_database_url


@contextlib.contextmanager
def throwaway_runtime() -> Iterator[Runtime]:
    folder = Path(tempfile.mkdtemp(prefix='ltw-'))
    runtime = build_runtime(default_database_url(folder), data_dir=folder)
    try:
        yield runtime
    finally:
        runtime.engine.dispose()
        shutil.rmtree(folder, ignore_errors=True)
