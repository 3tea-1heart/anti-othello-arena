"""Anti-Othello Arena — game engine package.

Two independent implementations live here:

* :mod:`engine.core`      — readable reference engine, any even board size
* :mod:`engine.bitboard`  — 8x8 bitboard engine used by search bots

They are cross-validated by ``tests/test_bitboard_equivalence.py``.
"""

from .core import (  # noqa: F401
    BLACK,
    EMPTY,
    WALL,
    WHITE,
    GameRecord,
    Position,
    initial_cells,
    opponent,
    replay_moves,
)
from .rules import (  # noqa: F401
    OBJECTIVES,
    Outcome,
    RuleSet,
    build_initial,
    decide,
    default_rulesets,
    objective_payload,
)

ENGINE_VERSION = "1.0.0"

__all__ = [
    "BLACK", "WHITE", "EMPTY", "WALL",
    "Position", "GameRecord", "opponent", "initial_cells", "replay_moves",
    "RuleSet", "Outcome", "decide", "build_initial", "default_rulesets",
    "objective_payload", "OBJECTIVES", "ENGINE_VERSION",
]
