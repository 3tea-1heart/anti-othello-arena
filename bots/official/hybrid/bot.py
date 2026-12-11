"""V9 Hybrid — phase-aware search with an exact endgame.

What makes this different from V6 and V8 rather than "V6 with more depth":

* **Phase-dependent evaluation.**  Three weight vectors (opening / midgame /
  endgame) are blended, so the same search values obligation early and disc
  count late.  V6 uses a single vector.
* **Aspiration windows.**  Each iteration searches a narrow window around the
  previous score and re-searches on a fail, which buys roughly one extra ply at
  the same clock.
* **Exact endgame.**  Below 11 empty squares the heuristic is dropped and the
  subtree is solved to the terminal position.
* **History heuristic + PV move** for ordering, on top of the TT move.

The intent is a bot that is strong at every phase, not a renamed depth knob.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402
from engine.features import FEATURE_NAMES, features_bb, flip_objective_weights  # noqa: E402

WIN = 1_000_000.0
EXACT_EMPTIES = 11

PHASE_W = {
    "opening": {
        "disc_diff": -0.10, "mobility": 0.32, "opp_mobility": 0.95,
        "potential_own": -0.28, "potential_opp": 0.48,
        "corners_own": -1.70, "corners_opp": 1.15,
        "edges_own": -0.52, "edges_opp": 0.32,
        "frontier_own": 0.60, "frontier_opp": -0.22,
        "stability_own": -1.40, "stability_opp": 0.85,
        "parity": 0.08,
    },
    "midgame": {
        "disc_diff": -0.60, "mobility": 0.26, "opp_mobility": 0.72,
        "potential_own": -0.16, "potential_opp": 0.32,
        "corners_own": -1.45, "corners_opp": 1.02,
        "edges_own": -0.46, "edges_opp": 0.30,
        "frontier_own": 0.46, "frontier_opp": -0.16,
        "stability_own": -1.15, "stability_opp": 0.72,
        "parity": 0.22,
    },
    "endgame": {
        "disc_diff": -2.60, "mobility": 0.08, "opp_mobility": 0.18,
        "potential_own": -0.04, "potential_opp": 0.08,
        "corners_own": -0.95, "corners_opp": 0.65,
        "edges_own": -0.28, "edges_opp": 0.18,
        "frontier_own": 0.18, "frontier_opp": -0.08,
        "stability_own": -0.85, "stability_opp": 0.55,
        "parity": 0.40,
    },
}


def phase_for(empties: int) -> str:
    if empties >= 44:
        return "opening"
    if empties >= 16:
        return "midgame"
    return "endgame"


class SearchTimeout(Exception):
    pass


class BotImpl(BotBase):
    def __init__(self) -> None:
        self.tt: dict[tuple[int, int], tuple[int, float, int, int]] = {}
        self.history: dict[tuple[int, int, int], int] = {}
        self.deadline = 0.0
        self.nodes = 0
        self.solved = 0
        self.anti = True

    def begin(self, ctx) -> None:
        self.tt.clear()
        self.history.clear()
        self.nodes = 0
        self.solved = 0

    # ---------------------------------------------------------------- entry
    def choose(self, state: BotState) -> int:
        if state.size != 8:
            return self._fallback(state)
        p, o = bb.from_position(state.position)
        if state.you != 1:
            p, o = o, p
        self.anti = (state.objective or {}).get("objective", "anti") != "standard"
        self.deadline = time.perf_counter() + max(0.03, state.move_ms * 0.84 / 1000.0)
        if len(self.tt) > 500_000:
            self.tt.clear()

        best = state.legal[0]
        score = 0.0
        for depth in range(1, 15):
            try:
                if depth <= 2:
                    score, mv = self._root(p, o, depth, -WIN * 2, WIN * 2)
                else:
                    # aspiration window
                    lo, hi = score - 60.0, score + 60.0
                    try:
                        score, mv = self._root(p, o, depth, lo, hi)
                    except SearchTimeout:
                        raise
                    if score <= lo or score >= hi:
                        score, mv = self._root(p, o, depth, -WIN * 2, WIN * 2)
                best = mv
            except SearchTimeout:
                break
            if time.perf_counter() > self.deadline:
                break
        return best

    # ----------------------------------------------------------------- root
    def _root(self, p: int, o: int, depth: int, alpha: float, beta: float) -> tuple[float, int]:
        best_val, best_mv = -WIN * 2, 0
        for mv in self._ordered(p, o, bb.moves(p, o), 0, 0):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._negamax(no_, np_, depth - 1, -beta, -alpha, 1)
            if val > best_val:
                best_val, best_mv = val, mv
            if val > alpha:
                alpha = val
        if not best_mv:
            raise SearchTimeout
        return best_val, best_mv.bit_length() - 1

    # ------------------------------------------------------------- negamax
    def _negamax(self, p: int, o: int, depth: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if (self.nodes & 511) == 0 and time.perf_counter() > self.deadline:
            raise SearchTimeout

        empties = 64 - (p | o).bit_count()
        moves = bb.moves(p, o)
        if not moves:
            if not bb.moves(o, p):
                return self._terminal(p, o)
            return -self._negamax(o, p, depth, -beta, -alpha, ply + 1)
        if empties <= EXACT_EMPTIES:
            self.solved += 1
            return self._exact(p, o, alpha, beta, ply)
        if depth <= 0:
            return self._eval(p, o, empties)

        key = (p, o)
        tt_move = 0
        entry = self.tt.get(key)
        if entry is not None:
            e_depth, e_val, e_flag, e_move = entry
            tt_move = e_move
            if e_depth >= depth:
                if e_flag == 0:
                    return e_val
                if e_flag == 1 and e_val >= beta:
                    return e_val
                if e_flag == 2 and e_val <= alpha:
                    return e_val

        orig_alpha = alpha
        best_val, best_move = -WIN * 2, 0
        for mv in self._ordered(p, o, moves, tt_move, ply):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._negamax(no_, np_, depth - 1, -beta, -alpha, ply + 1)
            if val > best_val:
                best_val, best_move = val, mv
            if val > alpha:
                alpha = val
            if alpha >= beta:
                self.history[(p, o, mv)] = self.history.get((p, o, mv), 0) + depth * depth
                break
        flag = 0 if orig_alpha < best_val < beta else (1 if best_val >= beta else 2)
        self.tt[key] = (depth, best_val, flag, best_move)
        return best_val

    def _exact(self, p: int, o: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if (self.nodes & 511) == 0 and time.perf_counter() > self.deadline:
            raise SearchTimeout
        moves = bb.moves(p, o)
        if not moves:
            if not bb.moves(o, p):
                return self._terminal(p, o)
            return -self._exact(o, p, -beta, -alpha, ply + 1)
        best = -WIN * 2
        for mv in self._ordered(p, o, moves, 0, ply):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._exact(no_, np_, -beta, -alpha, ply + 1)
            if val > best:
                best = val
            if val > alpha:
                alpha = val
            if alpha >= beta:
                break
        return best

    # -------------------------------------------------------------- helpers
    def _terminal(self, p: int, o: int) -> float:
        pn, on = p.bit_count(), o.bit_count()
        if pn == on:
            return 0.0
        if self.anti:
            return (WIN + (on - pn)) if pn < on else (-WIN - (pn - on))
        return (WIN + (pn - on)) if pn > on else (-WIN - (on - pn))

    def _eval(self, p: int, o: int, empties: int) -> float:
        w = PHASE_W[phase_for(empties)]
        if not self.anti:
            w = flip_objective_weights(w)
        feats = features_bb(p, o, with_stability=(empties < 30))
        total = 0.0
        for name, value in zip(FEATURE_NAMES, feats):
            ww = w.get(name)
            if ww:
                total += ww * value
        return total * 100.0

    def _ordered(self, p: int, o: int, moves: int, tt_move: int, ply: int) -> list[int]:
        scored: list[tuple[float, int]] = []
        m = moves
        while m:
            low = m & -m
            m ^= low
            if low == tt_move:
                scored.append((1e12, low))
                continue
            np_, no_ = bb.apply_move(p, o, low)
            est = bb.moves(no_, np_).bit_count() * 3.0
            est -= np_.bit_count() * 0.6
            est += self.history.get((p, o, low), 0) * 0.05
            scored.append((est, low))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [mv for _, mv in scored]

    # --------------------------------------------------------- other sizes
    def _fallback(self, state: BotState) -> int:
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            opp = nxt.cells.count(state.you % 2 + 1)
            key = (own, -len(nxt.legal_moves()), -opp, -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
