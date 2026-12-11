"""V6 Minimax — negamax + alpha-beta + iterative deepening + transposition table.

A real search bot, not a renamed greedy:

* negamax formulation so one code path handles both colours
* alpha-beta pruning with fail-soft bounds
* iterative deepening, so a time-out still leaves a usable move
* transposition table keyed on the exact (own, opponent) bitboards
* move ordering by a static estimate, best move from the TT tried first
* pass handling inside the search (a pass does not consume depth)
* terminal utility: winning the *anti* objective is worth far more than any
  heuristic difference, and the margin breaks ties

The evaluation is a compact hand-tuned vector; see ``engine/features.py``.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402
from engine.features import flip_objective_weights, score_bb  # noqa: E402

WIN = 1_000_000.0
WEIGHTS = {
    "disc_diff": -0.9,
    "mobility": 0.20,
    "opp_mobility": 0.55,
    "potential_own": -0.10,
    "potential_opp": 0.25,
    "corners_own": -1.30,
    "corners_opp": 0.95,
    "edges_own": -0.40,
    "edges_opp": 0.28,
    "frontier_own": 0.42,
    "frontier_opp": -0.16,
    "stability_own": -1.00,
    "stability_opp": 0.65,
    "parity": 0.18,
}
TT_LIMIT = 400_000


class SearchTimeout(Exception):
    pass


class BotImpl(BotBase):
    def __init__(self) -> None:
        self.tt: dict[tuple[int, int], tuple[int, float, int, int]] = {}
        self.deadline = 0.0
        self.nodes = 0
        self.weights = dict(WEIGHTS)
        self.anti = True

    def begin(self, ctx) -> None:
        self.tt.clear()
        self.nodes = 0

    # ---------------------------------------------------------------- entry
    def choose(self, state: BotState) -> int:
        if state.size != 8:
            return self._fallback(state)
        p, o = bb.from_position(state.position)
        if state.you != 1:
            p, o = o, p
        self._set_objective(state)

        budget = max(0.02, state.move_ms * 0.82 / 1000.0)
        self.deadline = time.perf_counter() + budget
        if len(self.tt) > TT_LIMIT:
            self.tt.clear()

        best = state.legal[0]
        for depth in range(1, 13):
            try:
                _, mv = self._search_root(p, o, depth)
                best = mv
            except SearchTimeout:
                break
            if time.perf_counter() > self.deadline:
                break
        return best

    # ----------------------------------------------------------------- root
    def _search_root(self, p: int, o: int, depth: int) -> tuple[float, int]:
        alpha, beta = -WIN * 2, WIN * 2
        best_val, best_mv = -WIN * 2, None
        for mv in self._ordered(p, o, bb.moves(p, o)):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._negamax(no_, np_, depth - 1, -beta, -alpha, 1)
            if val > best_val:
                best_val, best_mv = val, mv.bit_length() - 1
            if val > alpha:
                alpha = val
        if best_mv is None:
            raise SearchTimeout
        return best_val, best_mv

    # ------------------------------------------------------------- negamax
    def _negamax(self, p: int, o: int, depth: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if (self.nodes & 1023) == 0 and time.perf_counter() > self.deadline:
            raise SearchTimeout

        key = (p, o)
        entry = self.tt.get(key)
        tt_move = 0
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

        moves = bb.moves(p, o)
        if not moves:
            opp_moves = bb.moves(o, p)
            if not opp_moves:
                return self._terminal(p, o)
            return -self._negamax(o, p, depth, -beta, -alpha, ply + 1)

        if depth <= 0:
            return self._eval(p, o)

        orig_alpha = alpha
        best_val = -WIN * 2
        best_move = 0
        for mv in self._ordered(p, o, moves, tt_move):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._negamax(no_, np_, depth - 1, -beta, -alpha, ply + 1)
            if val > best_val:
                best_val, best_move = val, mv
            if val > alpha:
                alpha = val
            if alpha >= beta:
                break

        flag = 0 if orig_alpha < best_val < beta else (1 if best_val >= beta else 2)
        self.tt[key] = (depth, best_val, flag, best_move)
        return best_val

    # -------------------------------------------------------------- helpers
    def _terminal(self, p: int, o: int) -> float:
        pn, on = p.bit_count(), o.bit_count()
        if pn == on:
            return 0.0
        if self.anti:
            return (WIN + (on - pn)) if pn < on else (-WIN - (pn - on))
        return (WIN + (pn - on)) if pn > on else (-WIN - (on - pn))

    def _eval(self, p: int, o: int) -> float:
        # terminal-ish positions should be scored as wins, not heuristically
        if not bb.moves(p, o) and not bb.moves(o, p):
            return self._terminal(p, o)
        return score_bb(p, o, self.weights) * 100.0

    def _set_objective(self, state: BotState) -> None:
        obj = (state.objective or {}).get("objective", "anti")
        self.anti = obj != "standard"
        self.weights = dict(WEIGHTS) if self.anti else flip_objective_weights(WEIGHTS)

    def _ordered(self, p: int, o: int, moves: int, tt_move: int = 0) -> list[int]:
        """Order by a cheap static estimate, TT move first."""
        out: list[tuple[float, int]] = []
        m = moves
        while m:
            low = m & -m
            m ^= low
            if low == tt_move:
                out.append((1e9, low))
                continue
            np_, no_ = bb.apply_move(p, o, low)
            # prefer giving the opponent moves, and keeping own discs few
            est = bb.moves(no_, np_).bit_count() * 3.0 - np_.bit_count() * 0.5
            out.append((est, low))
        out.sort(key=lambda t: (-t[0], t[1]))
        return [mv for _, mv in out]

    # --------------------------------------------------------- other sizes
    def _fallback(self, state: BotState) -> int:
        """Sizes other than 8x8: one-ply anti-greedy with a mobility tilt."""
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            opp = nxt.cells.count(state.you % 2 + 1)
            mob = len(nxt.legal_moves())
            key = (own, -mob, -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
