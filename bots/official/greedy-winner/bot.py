"""V2 Greedy Winner — one-ply maximisation of own disc count.

Classic-Othello greed, transplanted into a misere game.  It exists as the
"wrong objective" control: if a bot that maximises its own discs still scores
respectably, the anti-objective is not being exploited by the other bots.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402


class BotImpl(BotBase):
    def choose(self, state: BotState) -> int:
        if state.size == 8:
            p, o = bb.from_position(state.position)
            if state.you != 1:
                p, o = o, p
            best_mv, best_key = None, None
            for mv in state.legal:
                np_, no_ = bb.apply_move(p, o, 1 << mv)
                key = (-np_.bit_count(), -mv)
                if best_key is None or key < best_key:
                    best_key, best_mv = key, mv
            return best_mv if best_mv is not None else state.legal[0]

        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            key = (-own, -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
