"""Genome representation and the genome-driven player.

A genome is deliberately small and readable: fourteen evaluation weights plus
three search parameters.  No neural network, no GPU — the whole point is that a
human can read the champion's parameters and understand what it learned.
"""

from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from engine import bitboard as bb
from engine.features import FEATURE_NAMES

from arena.botapi import BotBase, BotState

WIN = 1_000_000.0

#: Searchable bounds.  Weights are symmetric around zero because the sign is
#: part of what evolution is supposed to discover (a corner may be good or bad
#: depending on the objective, and the trainer must not assume which).
WEIGHT_BOUNDS: dict[str, tuple[float, float]] = {
    "disc_diff": (-3.0, 3.0),
    "mobility": (-1.5, 1.5),
    "opp_mobility": (-1.5, 1.5),
    "potential_own": (-1.2, 1.2),
    "potential_opp": (-1.2, 1.2),
    "corners_own": (-3.0, 3.0),
    "corners_opp": (-3.0, 3.0),
    "edges_own": (-2.0, 2.0),
    "edges_opp": (-2.0, 2.0),
    "frontier_own": (-2.0, 2.0),
    "frontier_opp": (-2.0, 2.0),
    "stability_own": (-3.0, 3.0),
    "stability_opp": (-3.0, 3.0),
    "parity": (-1.0, 1.0),
}

SEARCH_BOUNDS: dict[str, tuple[float, float]] = {
    "depth": (1.0, 4.0),
    "endgame_empties": (3.0, 12.0),
    "time_fraction": (0.40, 0.95),
}

#: Seed weights: a competent but clearly improvable hand vector.  Training must
#: beat this, otherwise there is nothing to promote.
SEED_WEIGHTS: dict[str, float] = {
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
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


@dataclass
class Genome:
    weights: dict[str, float]
    search: dict[str, float]
    generation: int = 0
    fitness: float | None = None
    name: str = "Evolution-G0000"
    parents: list[str] = field(default_factory=list)
    notes: str = ""

    # ------------------------------------------------------------ creation
    @staticmethod
    def seed(generation: int = 0) -> "Genome":
        return Genome(
            weights=dict(SEED_WEIGHTS),
            search={"depth": 3.0, "endgame_empties": 8.0, "time_fraction": 0.80},
            generation=generation,
            name=f"Evolution-G{generation:04d}",
        )

    @staticmethod
    def random(rng: random.Random, generation: int = 0) -> "Genome":
        weights = {k: round(rng.uniform(lo, hi) * 0.55, 5)
                   for k, (lo, hi) in WEIGHT_BOUNDS.items()}
        search = {
            "depth": float(rng.randint(2, 3)),
            "endgame_empties": float(rng.randint(5, 10)),
            "time_fraction": round(rng.uniform(0.55, 0.85), 3),
        }
        return Genome(weights=weights, search=search, generation=generation,
                      name=f"Evolution-G{generation:04d}")

    # ------------------------------------------------------------- hashing
    @property
    def hash(self) -> str:
        payload = json.dumps({"w": self.weights, "s": self.search}, sort_keys=True)
        return hashlib.sha1(payload.encode()).hexdigest()[:12]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "generation": self.generation,
            "weights": {k: round(v, 6) for k, v in self.weights.items()},
            "search": {
                "depth": int(round(self.search["depth"])),
                "endgame_empties": int(round(self.search["endgame_empties"])),
                "time_fraction": round(self.search["time_fraction"], 4),
            },
            "fitness": None if self.fitness is None else round(self.fitness, 5),
            "parents": list(self.parents),
            "hash": self.hash,
            "notes": self.notes,
        }

    @staticmethod
    def from_dict(d: Mapping[str, Any]) -> "Genome":
        weights = {k: float(d["weights"].get(k, SEED_WEIGHTS.get(k, 0.0)))
                   for k in WEIGHT_BOUNDS}
        search = {
            "depth": float(d.get("search", {}).get("depth", 3)),
            "endgame_empties": float(d.get("search", {}).get("endgame_empties", 8)),
            "time_fraction": float(d.get("search", {}).get("time_fraction", 0.8)),
        }
        return Genome(
            weights=weights,
            search=search,
            generation=int(d.get("generation", 0)),
            fitness=d.get("fitness"),
            name=d.get("name", "Evolution"),
            parents=list(d.get("parents", [])),
            notes=d.get("notes", ""),
        )

    def save(self, path: Path | str) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path

    @staticmethod
    def load(path: Path | str) -> "Genome":
        return Genome.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    # --------------------------------------------------------- variation
    def mutated(self, rng: random.Random, rate: float, scale: float = 0.35) -> "Genome":
        w = dict(self.weights)
        for k, (lo, hi) in WEIGHT_BOUNDS.items():
            if rng.random() < rate:
                w[k] = round(_clamp(w[k] + rng.gauss(0, scale * (hi - lo) * 0.35), lo, hi), 6)
        s = dict(self.search)
        if rng.random() < rate:
            s["depth"] = float(_clamp(round(s["depth"] + rng.choice((-1, 0, 1))), *SEARCH_BOUNDS["depth"]))
        if rng.random() < rate:
            s["endgame_empties"] = float(_clamp(round(s["endgame_empties"] + rng.choice((-2, -1, 1, 2))),
                                                *SEARCH_BOUNDS["endgame_empties"]))
        if rng.random() < rate:
            s["time_fraction"] = round(_clamp(s["time_fraction"] + rng.gauss(0, 0.08),
                                              *SEARCH_BOUNDS["time_fraction"]), 4)
        return Genome(weights=w, search=s, generation=self.generation,
                      name=self.name, parents=[self.hash])

    @staticmethod
    def crossover(a: "Genome", b: "Genome", rng: random.Random) -> "Genome":
        w = {}
        for k in WEIGHT_BOUNDS:
            if rng.random() < 0.5:
                w[k] = a.weights[k]
            else:
                # blend, which keeps the search in the convex hull of the parents
                alpha = rng.random()
                w[k] = round(alpha * a.weights[k] + (1 - alpha) * b.weights[k], 6)
        s = {k: (a.search[k] if rng.random() < 0.5 else b.search[k]) for k in SEARCH_BOUNDS}
        return Genome(weights=w, search=s, generation=max(a.generation, b.generation),
                      parents=[a.hash, b.hash])

    def distance(self, other: "Genome") -> float:
        """Normalised L1 distance — used to keep the population diverse."""
        total = 0.0
        for k, (lo, hi) in WEIGHT_BOUNDS.items():
            total += abs(self.weights[k] - other.weights[k]) / (hi - lo)
        total += abs(self.search["depth"] - other.search["depth"]) / 3.0
        total += abs(self.search["endgame_empties"] - other.search["endgame_empties"]) / 9.0
        total += abs(self.search["time_fraction"] - other.search["time_fraction"]) / 0.55
        return total / (len(WEIGHT_BOUNDS) + 3)


# --------------------------------------------------------------------------
# The player
# --------------------------------------------------------------------------

class GenomeBot(BotBase):
    """Plays using a genome: shallow alpha-beta plus the evolved evaluation."""

    def __init__(self, genome: Genome, time_ms: int = 60) -> None:
        self.genome = genome
        self.time_ms = time_ms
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
        budget = max(0.005, state.move_ms * float(self.genome.search["time_fraction"]) / 1000.0)
        self.deadline = time.perf_counter() + budget
        max_depth = int(round(self.genome.search["depth"]))
        best = state.legal[0]
        for depth in range(1, max_depth + 1):
            try:
                _, mv = self._root(p, o, depth)
                best = mv
            except _Timeout:
                break
            if time.perf_counter() > self.deadline:
                break
        return best

    def _root(self, p: int, o: int, depth: int) -> tuple[float, int]:
        best_val, best_mv = -WIN * 2, 0
        for mv in self._order(p, o):
            np_, no_ = bb.apply_move(p, o, mv)
            val = -self._negamax(no_, np_, depth - 1, -WIN * 2, WIN * 2, 1)
            if val > best_val:
                best_val, best_mv = val, mv
        if not best_mv:
            raise _Timeout
        return best_val, best_mv.bit_length() - 1

    def _negamax(self, p: int, o: int, depth: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if (self.nodes & 127) == 0 and time.perf_counter() > self.deadline:
            raise _Timeout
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
        empties = 64 - (p | o).bit_count()
        if depth <= 0:
            if empties <= int(round(self.genome.search["endgame_empties"])):
                return self._exact(p, o, alpha, beta, ply)
            return self._eval(p, o)
        best = -WIN * 2
        for mv in self._order(p, o, moves):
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
        if (self.nodes & 127) == 0 and time.perf_counter() > self.deadline:
            raise _Timeout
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
        for mv in self._order(p, o, moves):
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
        # cheap features only: stability is too expensive inside a search leaf
        from engine.features import features_bb

        feats = features_bb(p, o, with_stability=False)
        total = 0.0
        for name, value in zip(FEATURE_NAMES, feats):
            total += self.genome.weights.get(name, 0.0) * value
        return total * 100.0

    def _order(self, p: int, o: int, moves: int | None = None) -> list[int]:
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

    def _fallback(self, state: BotState) -> int:
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            key = (own, -len(nxt.legal_moves()), -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]


class _Timeout(Exception):
    pass
