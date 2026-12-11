"""V8 Endgame Solver — exact play once the tree is small enough.

Two regimes, deliberately different from V6:

* **Endgame** (<= ``SOLVE_EMPTIES`` empty squares): full-width negamax to the
  terminal position with alpha-beta, no heuristic at all.  The value returned
  is the true anti-Othello outcome, so the bot plays perfectly inside the
  solved horizon.
* **Before that**: a *delay* policy.  It does not try to be clever, it tries to
  postpone the moment when the game becomes decided: keep the opponent's move
  supply large, keep own discs few, and never take a corner unless forced.

Because the solved horizon is exact, this bot is the ground truth for small
boards (4x4 is solved from move one).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402

CORNERS = bb._bit(0, 0) | bb._bit(0, 7) | bb._bit(7, 0) | bb._bit(7, 7)
SOLVE_EMPTIES = 13
WIN = 1_000_000.0


class SearchTimeout(Exception):
    pass


class BotImpl(BotBase):
    def __init__(self) -> None:
        self.deadline = 0.0
        self.nodes = 0

    def begin(self, ctx) -> None:
        self.nodes = 0

    def choose(self, state: BotState) -> int:
        if state.size != 8:
            return self._fallback(state)
        p, o = bb.from_position(state.position)
        if state.you != 1:
            p, o = o, p

        empties = 64 - (p | o).bit_count()
        self.deadline = time.perf_counter() + max(0.05, state.move_ms * 0.85 / 1000.0)

        if empties <= SOLVE_EMPTIES:
            try:
                best_mv, _ = self._solve_root(p, o)
                return best_mv
            except SearchTimeout:
                pass  # fall through to the delay policy
        return self._delay_move(p, o, state)

    # ------------------------------------------------------------- solving
    def _solve_root(self, p: int, o: int) -> tuple[int, float]:
        best_mv, best_val = 0, -WIN * 2
        for mv in self._ordered(p, o):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._exact(no_, np_, -WIN * 2, WIN * 2, 1)
            if val > best_val:
                best_val, best_mv = val, mv
        if not best_mv:
            raise SearchTimeout
        return best_mv.bit_length() - 1, best_val

    def _exact(self, p: int, o: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if (self.nodes & 511) == 0 and time.perf_counter() > self.deadline:
            raise SearchTimeout
        moves = bb.moves(p, o)
        if not moves:
            if not bb.moves(o, p):
                pn, on = p.bit_count(), o.bit_count()
                if pn < on:
                    return WIN + (on - pn)
                if pn > on:
                    return -WIN - (pn - on)
                return 0.0
            return -self._exact(o, p, -beta, -alpha, ply + 1)
        best = -WIN * 2
        for mv in self._ordered(p, o, moves):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._exact(no_, np_, -beta, -alpha, ply + 1)
            if val > best:
                best = val
            if val > alpha:
                alpha = val
            if alpha >= beta:
                break
        return best

    def _ordered(self, p: int, o: int, moves: int | None = None) -> list[int]:
        mask = bb.moves(p, o) if moves is None else moves
        scored: list[tuple[int, int]] = []
        while mask:
            low = mask & -mask
            mask ^= low
            np_, no_ = bb.apply_move(p, o, low)
            # in the endgame, fewer own discs and a stuck opponent is what we want
            key = np_.bit_count() * 2 - bb.moves(no_, np_).bit_count()
            scored.append((key, low))
        scored.sort(key=lambda t: (t[0], t[1]))
        return [mv for _, mv in scored]

    # ------------------------------------------------------- delay policy
    def _delay_move(self, p: int, o: int, state: BotState) -> int:
        best_mv, best_key = None, None
        mask = bb.moves(p, o)
        while mask:
            low = mask & -mask
            mask ^= low
            idx = low.bit_length() - 1
            np_, no_ = bb.apply_move(p, o, low)
            empty = ~(np_ | no_) & bb.FULL
            adj = 0
            for sh in bb.SHIFTS:
                adj |= sh(empty)
            opp_mob = bb.moves(no_, np_).bit_count()
            own_frontier = (np_ & adj).bit_count()
            corner = 1 if (np_ & CORNERS & ~(p & CORNERS)) else 0
            key = (
                -corner,                       # never take a fresh corner
                -(opp_mob if opp_mob else -50),  # keep them mobile
                -own_frontier,                 # be capturable
                np_.bit_count(),
                idx,
            )
            if best_key is None or key < best_key:
                best_key, best_mv = key, idx
        return best_mv if best_mv is not None else state.legal[0]

    # --------------------------------------------------------- other sizes
    #: Solve from the very first move on 4x4 (the whole tree is ~6k nodes), and
    #: from a deeper horizon on larger boards where the tree explodes.
    SOLVE_HORIZON = {4: 16, 6: 13, 10: 9, 12: 8}

    def _fallback(self, state: BotState) -> int:
        """Exact play inside the solved horizon, one-ply elsewhere."""
        size = state.size
        empties = state.position.empty_count()
        if empties <= self.SOLVE_HORIZON.get(size, 10):
            return self._ref_exact_root(state)
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            key = (own, -len(nxt.legal_moves()), -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]

    def _ref_exact_root(self, state: BotState) -> int:
        """Exact negamax on the reference engine, for boards other than 8x8.

        ``solve`` returns a value from the perspective of ``pos.to_move``, so a
        pass (same side to move again) must not negate.
        """
        deadline = time.perf_counter() + max(0.05, state.move_ms * 0.85 / 1000.0)
        me = state.you

        def solve(pos, alpha, beta):
            if time.perf_counter() > deadline:
                raise SearchTimeout
            legal = pos.legal_moves()
            if not legal:
                b, w = pos.counts()
                mine, theirs = (b, w) if pos.to_move == me else (w, b)
                if mine < theirs:
                    return WIN + (theirs - mine)
                if mine > theirs:
                    return -WIN - (mine - theirs)
                return 0.0
            best = -WIN * 2
            for mv in legal:
                nxt, _ = pos.play(mv)
                if nxt.to_move == pos.to_move:      # opponent had to pass
                    val = solve(nxt, alpha, beta)
                else:
                    val = -solve(nxt, -beta, -alpha)
                if val > best:
                    best = val
                if best > alpha:
                    alpha = best
                if alpha >= beta:
                    break
            return best

        best_mv, best_val = state.legal[0], -WIN * 2
        try:
            for mv in state.legal:
                nxt, _ = state.position.play(mv)
                val = solve(nxt, -WIN * 2, WIN * 2)
                # solve() returns the value for *nxt.to_move*.  If the turn
                # actually changed hands, flip it to our point of view; if the
                # opponent had to pass, the value is already ours.
                if nxt.to_move != state.position.to_move:
                    val = -val
                if val > best_val:
                    best_val, best_mv = val, mv
        except SearchTimeout:
            pass
        return best_mv
