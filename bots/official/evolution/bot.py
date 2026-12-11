"""VX Evolution — the trainable bot.

Its evaluation weights and search budget come from ``genome.json`` in this
directory, written by ``arena train``.  If no genome is present it falls back to
the embedded seed genome, so the bot always runs.

The genome is a plain dictionary of feature weights plus a small number of
search parameters.  Nothing here is a neural network: the point is an
*interpretable* parameter vector that can be evolved on a laptop CPU and then
read by a human.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402
from engine.features import FEATURE_NAMES, features_bb  # noqa: E402

WIN = 1_000_000.0

#: Seed genome — the starting point before any training.  Replaced by
#: ``genome.json`` as soon as the evolution lab produces a champion.
SEED_GENOME = {
    "weights": {
        "disc_diff": -0.75,
        "mobility": 0.24,
        "opp_mobility": 0.68,
        "potential_own": -0.18,
        "potential_opp": 0.34,
        "corners_own": -1.50,
        "corners_opp": 1.05,
        "edges_own": -0.48,
        "edges_opp": 0.30,
        "frontier_own": 0.50,
        "frontier_opp": -0.18,
        "stability_own": -1.20,
        "stability_opp": 0.74,
        "parity": 0.20,
    },
    "search": {"depth": 3, "endgame_empties": 8, "time_fraction": 0.80},
    "generation": 0,
    "fitness": None,
    "name": "Evolution-G0000",
}


def load_genome() -> dict:
    path = HERE / "genome.json"
    if not path.exists():
        return dict(SEED_GENOME)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a corrupt genome must not break the bot
        return dict(SEED_GENOME)
    genome = dict(SEED_GENOME)
    genome.update(data)
    weights = dict(SEED_GENOME["weights"])
    weights.update(data.get("weights", {}))
    genome["weights"] = weights
    search = dict(SEED_GENOME["search"])
    search.update(data.get("search", {}))
    genome["search"] = search
    return genome


class SearchTimeout(Exception):
    pass


class BotImpl(BotBase):
    def __init__(self) -> None:
        self.genome = load_genome()
        self.weights = self.genome["weights"]
        self.search = self.genome["search"]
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

        fraction = float(self.search.get("time_fraction", 0.8))
        self.deadline = time.perf_counter() + max(0.02, state.move_ms * fraction / 1000.0)
        max_depth = int(self.search.get("depth", 3))

        best = state.legal[0]
        for depth in range(1, max_depth + 1):
            try:
                _, mv = self._root(p, o, depth)
                best = mv
            except SearchTimeout:
                break
            if time.perf_counter() > self.deadline:
                break
        return best

    # ----------------------------------------------------------------- root
    def _root(self, p: int, o: int, depth: int) -> tuple[float, int]:
        best_val, best_mv = -WIN * 2, 0
        for mv in self._ordered(p, o):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._negamax(no_, np_, depth - 1, -WIN * 2, WIN * 2, 1)
            if val > best_val:
                best_val, best_mv = val, mv
        if not best_mv:
            raise SearchTimeout
        return best_val, best_mv.bit_length() - 1

    def _negamax(self, p: int, o: int, depth: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if (self.nodes & 255) == 0 and time.perf_counter() > self.deadline:
            raise SearchTimeout
        empties = 64 - (p | o).bit_count()
        moves = bb.moves(p, o)
        if not moves:
            if not bb.moves(o, p):
                pn, on = p.bit_count(), o.bit_count()
                if pn < on:
                    return WIN + (on - pn)
                if pn > on:
                    return -WIN - (pn - on)
                return 0.0
            return -self._negamax(o, p, depth, -beta, -alpha, ply + 1)
        if depth <= 0:
            if empties <= int(self.search.get("endgame_empties", 8)):
                return self._exact(p, o, alpha, beta, ply)
            return self._eval(p, o)

        best = -WIN * 2
        for mv in self._ordered(p, o, moves):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._negamax(no_, np_, depth - 1, -beta, -alpha, ply + 1)
            if val > best:
                best = val
            if val > alpha:
                alpha = val
            if alpha >= beta:
                break
        return best

    def _exact(self, p: int, o: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if (self.nodes & 255) == 0 and time.perf_counter() > self.deadline:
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

    def _eval(self, p: int, o: int) -> float:
        feats = features_bb(p, o, with_stability=False)
        total = 0.0
        for name, value in zip(FEATURE_NAMES, feats):
            w = self.weights.get(name)
            if w:
                total += w * value
        return total * 100.0

    def _ordered(self, p: int, o: int, moves: int | None = None) -> list[int]:
        mask = bb.moves(p, o) if moves is None else moves
        scored: list[tuple[float, int]] = []
        while mask:
            low = mask & -mask
            mask ^= low
            np_, no_ = bb.apply_move(p, o, low)
            est = bb.moves(no_, np_).bit_count() * 2.0 - np_.bit_count() * 0.5
            scored.append((-est, low))
        scored.sort(key=lambda t: (t[0], t[1]))
        return [mv for _, mv in scored]

    # --------------------------------------------------------- other sizes
    def _fallback(self, state: BotState) -> int:
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            key = (own, -len(nxt.legal_moves()), -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
