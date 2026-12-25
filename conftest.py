"""Make the repository root importable without installing the package.

pytest applies the same path handling to root-level conftest files as it does to
test modules, so this file is what puts the repository root on ``sys.path`` for
the session.  The explicit insert keeps that true when pytest is invoked from
somewhere else.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
