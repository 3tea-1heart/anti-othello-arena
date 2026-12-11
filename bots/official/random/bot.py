"""V0 Random — uniform choice among legal moves.

Deterministic for a given (seed, move_no) pair so a game can be reproduced
exactly.  This is the floor of the ladder: any bot that cannot beat Random
reliably is not doing anything useful.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402


class BotImpl(BotBase):
    def choose(self, state: BotState) -> int:
        rng = random.Random((state.seed * 1_000_003) ^ (state.move_no * 7919) ^ state.you)
        return rng.choice(state.legal)
