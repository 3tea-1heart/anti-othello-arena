"""V4 Mobility Controller — control who is *forced* to move.

The engine of Anti-Othello is obligation, not ownership.  If the opponent has
no legal move they must pass, which hands the obligation back to you: you are
forced to place a disc, and every disc you place is a point against you.

So this bot optimises a single quantity: keep the opponent's move supply
healthy, keep my own move supply thin, and never let the opponent run dry.

    score =  +3.0 * opponent_mobility
             +1.2 * opponent_potential_mobility
             -2.2 * own_mobility
             -0.8 * own_potential_mobility
             -400  if opponent has zero moves   (I am now forced)

One ply of search, but a completely different objective from V1/V2.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402

W_OPP_MOB = 3.0
W_OPP_POT = 1.2
W_OWN_MOB = -2.2
W_OWN_POT = -0.8
FORCED_PENALTY = -400.0
CORNER_AVOID = -55.0


class BotImpl(BotBase):
    def choose(self, state: BotState) -> int:
        if state.size == 8:
            return self._choose_bb(state)
        return self._choose_ref(state)

    def _choose_bb(self, state: BotState) -> int:
        p, o = bb.from_position(state.position)
        if state.you != 1:
            p, o = o, p

        best_mv, best_key = None, None
        for mv in state.legal:
            np_, no_ = bb.apply_move(p, o, 1 << mv)
            empty = ~(np_ | no_) & bb.FULL
            adj_empty = 0
            for sh in bb.SHIFTS:
                adj_empty |= sh(empty)

            opp_mob = bb.moves(no_, np_).bit_count()
            own_mob = bb.moves(np_, no_).bit_count()
            opp_pot = (empty & _adj(no_)).bit_count()
            own_pot = (empty & _adj(np_)).bit_count()

            val = (
                W_OPP_MOB * opp_mob
                + W_OPP_POT * opp_pot
                + W_OWN_MOB * own_mob
                + W_OWN_POT * own_pot
                + (FORCED_PENALTY if opp_mob == 0 else 0.0)
                + CORNER_AVOID * (np_ & CORNER_MASK).bit_count()
            )
            key = (-val, -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]

    def _choose_ref(self, state: BotState) -> int:
        from engine.core import Position

        size = state.size
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            # opponent's move supply right after my move
            opp_view = Position(size=size, cells=nxt.cells, to_move=state.you % 2 + 1)
            opp_mob = len(opp_view.legal_moves())
            # my own move supply if it were my turn again
            my_view = Position(size=size, cells=nxt.cells, to_move=state.you)
            own_mob = len(my_view.legal_moves())
            val = (
                W_OPP_MOB * opp_mob
                + W_OWN_MOB * own_mob
                + (FORCED_PENALTY if opp_mob == 0 else 0.0)
            )
            key = (-val, -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]


CORNER_MASK = bb._bit(0, 0) | bb._bit(0, 7) | bb._bit(7, 0) | bb._bit(7, 7)


def _adj(x: int) -> int:
    out = 0
    for sh in bb.SHIFTS:
        out |= sh(x)
    return out
