"""Pytest bootstrap: makes the repository root importable as ``engine``/``arena``."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
