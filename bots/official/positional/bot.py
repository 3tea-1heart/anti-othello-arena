"""V5 Positional — multi-feature evaluation with phase-dependent weights.

Ten features, three phases, and a two-ply lookahead (my move, opponent's best
reply).  The weights are hand-written but the *structure* is the same one the
evolution lab learns, which makes V5 a fair baseline for "did training help?".

Features (see ``engine/features.py``): disc difference, own/opponent mobility,
own/opponent potential mobility, corners, edges, frontier discs, approximate
stability and parity.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402
from engine.features import FEATURE_NAMES, features_bb  # noqa: E402

# Per-phase weights.  Disc count only becomes decisive late; in the opening the
# bot cares about obligations (mobility, frontier) and about not hoarding
# permanent discs (corners, stability).
PHASE_WEIGHTS: dict[str, dict[str, float]] = {
    "opening": {
        "disc_diff": -0.15,
        "mobility": 0.30,
        "opp_mobility": 0.90,
        "potential_own": -0.25,
        "potential_opp": 0.45,
        "corners_own": -1.60,
        "corners_opp": 1.10,
        "edges_own": -0.50,
        "edges_opp": 0.30,
        "frontier_own": 0.55,
        "frontier_opp": -0.20,
        "stability_own": -1.30,
        "stability_opp": 0.80,
        "parity": 0.10,
    },
    "midgame": {
        "disc_diff": -0.55,
        "mobility": 0.25,
        "opp_mobility": 0.70,
        "potential_own": -0.15,
        "potential_opp": 0.30,
        "corners_own": -1.40,
        "corners_opp": 1.00,
        "edges_own": -0.45,
        "edges_opp": 0.30,
        "frontier_own": 0.45,
        "frontier_opp": -0.15,
        "stability_own": -1.10,
        "stability_opp": 0.70,
        "parity": 0.20,
    },
    "endgame": {
        "disc_diff": -2.20,
        "mobility": 0.10,
        "opp_mobility": 0.20,
        "potential_own": -0.05,
        "potential_opp": 0.10,
        "corners_own": -1.00,
        "corners_opp": 0.70,
        "edges_own": -0.30,
        "edges_opp": 0.20,
        "frontier_own": 0.20,
        "frontier_opp": -0.10,
        "stability_own": -0.90,
        "stability_opp": 0.60,
        "parity": 0.35,
    },
}


def phase_for(empties: int) -> str:
    if empties >= 44:
        return "opening"
    if empties >= 16:
        return "midgame"
    return "endgame"


def eval_bb(player: int, opp: int) -> float:
    empties = 64 - (player | opp).bit_count()
    w = PHASE_WEIGHTS[phase_for(empties)]
    feats = features_bb(player, opp, with_stability=True)
    return sum(w.get(name, 0.0) * v for name, v in zip(FEATURE_NAMES, feats))


class BotImpl(BotBase):
    def choose(self, state: BotState) -> int:
        if state.size == 8:
            return self._choose_bb(state)
        return self._choose_ref(state)

    def _choose_bb(self, state: BotState) -> int:
        p, o = bb.from_position(state.position)
        if state.you != 1:
            p, o = o, p

        best_mv, best_val = None, None
        for mv in state.legal:
            np_, no_ = bb.apply_move(p, o, 1 << mv)
            # opponent's best reply by the same evaluation
            opp_moves = bb.moves(no_, np_)
            if opp_moves:
                worst = None
                m = opp_moves
                while m:
                    low = m & -m
                    idx = low.bit_length() - 1
                    m ^= low
                    np2, no2 = bb.apply_move(no_, np_, low)
                    # eval_bb is already expressed from *my* point of view
                    # (no2 = my discs after their reply), so no negation here.
                    v = eval_bb(no2, np2)
                    if worst is None or v < worst:
                        worst = v
                val = worst
            else:
                val = eval_bb(np_, no_)
            key = (-val, -mv)
            if best_val is None or key < best_val:
                best_val, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]

    def _choose_ref(self, state: BotState) -> int:
        best_mv, best_val = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            opp = nxt.cells.count(state.you % 2 + 1)
            empties = nxt.empty_count()
            w = PHASE_WEIGHTS[phase_for(empties)]
            val = w["disc_diff"] * ((own - opp) / float(state.size ** 2))
            val += w["opp_mobility"] * len(nxt.legal_moves())
            key = (-val, -mv)
            if best_val is None or key < best_val:
                best_val, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
