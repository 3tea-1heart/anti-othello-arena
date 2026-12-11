"""V3 Corner Poison — deliberately feed the opponent stable discs.

In Anti-Othello a corner is the worst thing you can own: it can never be
flipped, so it is a permanent disc, and permanent discs are permanent points
*against* you.  This bot therefore does not simply negate a classic
positional-weight matrix.  It searches one move ahead and asks a different
question:

    "after my move, how many corners can my opponent be *forced or tempted*
     to take, and how many permanent discs am I carrying myself?"

Scoring (from my point of view, higher = better):
  * own corner taken        : very bad
  * opponent corner offered : very good
  * own stable discs        : bad (dead weight)
  * opponent stable discs   : good
  * own frontier discs      : good (they can be captured, which is the point)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402
from engine.features import CORNERS, EDGE_NON_CORNER, _stable_approx  # noqa: E402

W_OWN_CORNER = -900.0
W_OPP_CORNER_CHANCE = 260.0
W_OWN_STABLE = -7.0
W_OPP_STABLE = 5.0
W_OWN_FRONTIER = 3.0
W_OWN_EDGE = -4.0
W_OPP_MOBILITY = 2.0
W_OWN_MOBILITY = -1.0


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
        empty = ~(p | o) & bb.FULL
        adj_empty = 0
        for sh in bb.SHIFTS:
            adj_empty |= sh(empty)

        best_mv, best_val = None, None
        for mv in state.legal:
            np_, no_ = bb.apply_move(p, o, 1 << mv)
            own_corners = (np_ & CORNERS).bit_count()
            opp_corners = (no_ & CORNERS).bit_count()
            # corners the opponent can grab on their next turn
            opp_moves = bb.moves(no_, np_)
            opp_corner_chances = (opp_moves & CORNERS).bit_count()
            own_stable = _stable_approx(np_, no_).bit_count()
            opp_stable = _stable_approx(no_, np_).bit_count()
            own_frontier = (np_ & adj_empty).bit_count()
            own_edges = (np_ & EDGE_NON_CORNER).bit_count()

            val = (
                W_OWN_CORNER * own_corners
                + W_OPP_CORNER_CHANCE * (opp_corner_chances + 0.5 * opp_corners)
                + W_OWN_STABLE * own_stable
                + W_OPP_STABLE * opp_stable
                + W_OWN_FRONTIER * own_frontier
                + W_OWN_EDGE * own_edges
                + W_OPP_MOBILITY * opp_moves.bit_count()
                + W_OWN_MOBILITY * bb.moves(np_, no_).bit_count()
            )
            key = (-val, -mv)
            if best_val is None or key < best_val:
                best_val, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]

    # -------------------------------------------------------- other sizes
    def _choose_ref(self, state: BotState) -> int:
        size = state.size
        corners = {0, size - 1, size * size - size, size * size - 1}
        best_mv, best_val = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            opp = nxt.cells.count(state.you % 2 + 1)
            own_corners = sum(1 for c in corners if nxt.cells[c] == state.you)
            opp_corners = sum(1 for c in corners if nxt.cells[c] == state.you % 2 + 1)
            val = (
                W_OWN_CORNER * own_corners
                + W_OPP_CORNER_CHANCE * opp_corners
                - 1.0 * own
                + 0.6 * opp
            )
            key = (-val, -mv)
            if best_val is None or key < best_val:
                best_val, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
