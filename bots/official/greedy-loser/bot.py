"""V1 Greedy Loser — one-ply minimisation of own disc count.

The most obvious misere heuristic: after my move, how many discs do I own?
Pick the move that leaves me with the fewest.  Ties are broken by giving the
opponent more legal moves, which is the cheapest way to keep the pressure on.

This bot is deliberately shallow: it is the control that tells us whether
"just take fewer discs" is enough, or whether the game needs real search.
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
            return self._choose_bb(state)
        return self._choose_ref(state)

    # ------------------------------------------------------------------ 8x8
    def _choose_bb(self, state: BotState) -> int:
        p, o = bb.from_position(state.position)
        if state.you != 1:
            p, o = o, p
        best_mv, best_key = None, None
        for mv in state.legal:
            np_, no_ = bb.apply_move(p, o, 1 << mv)
            own = np_.bit_count()
            opp_mob = bb.moves(no_, np_).bit_count()
            key = (own, -opp_mob, -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]

    # -------------------------------------------------------- other sizes
    def _choose_ref(self, state: BotState) -> int:
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, flipped = state.position.play(mv)
            own = nxt.cells.count(state.you)
            opp = nxt.cells.count(nxt.to_move)
            key = (own, -opp, -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
