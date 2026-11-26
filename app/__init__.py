# Transitional bridge (ADR-0004, rule M3): while the v1 coexists with LTW 2.0, it may use the pieces already moved
# to src/feid_quality. Never the other way around (M1). This file disappears together with app/.
import sys as _sys
from pathlib import Path as _Path

_SRC = _Path(__file__).resolve().parent.parent / 'src'
if _SRC.is_dir() and str(_SRC) not in _sys.path:
    _sys.path.insert(0, str(_SRC))
