"""Positional features and parameterised evaluation.

All features are expressed **from one player's point of view**, and the total
score is always "higher is better for that player".  In Anti-Othello that means
a sensible weight vector gives a *negative* weight to own disc count: you want
to own as few discs as possible when the game ends.

The same feature set is used by the hand-tuned official bots and by the
evolution lab's genome, so a learned weight vector is directly comparable with
a hand-written one.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Mapping

from .core import BLACK, WHITE, Position
from . import bitboard as bb

FEATURE_NAMES: tuple[str, ...] = (
    "disc_diff",        # (own - opp) / 64
    "mobility",         # own legal moves / 20
    "opp_mobility",     # opponent legal moves / 20
    "potential_own",    # own empty-neighbour cells / 20
    "potential_opp",
    "corners_own",      # own corner discs / 4
    "corners_opp",
    "edges_own",        # own non-corner edge discs / 24
    "edges_opp",
    "frontier_own",     # own discs adjacent to an empty cell / 32
    "frontier_opp",
    "stability_own",    # approximately stable own discs / 32
    "stability_opp",
    "parity",           # +1 if the player to move takes the last empty cell
)

#: A defensible hand-written starting point for Anti-Othello on 8x8.
#: Negative disc weight, negative corner weight (corners are *permanent* discs,
#: i.e. permanent liability), positive opponent-mobility weight.
DEFAULT_WEIGHTS: dict[str, float] = {
    "disc_diff": -1.00,
    "mobility": 0.15,
    "opp_mobility": 0.35,
    "potential_own": 0.10,
    "potential_opp": 0.20,
    "corners_own": -1.20,
    "corners_opp": 0.90,
    "edges_own": -0.45,
    "edges_opp": 0.35,
    "frontier_own": -0.60,
    "frontier_opp": 0.25,
    "stability_own": -0.90,
    "stability_opp": 0.55,
    "parity": 0.20,
}

#: Phase multipliers let one weight vector behave differently as the game fills
#: up.  ``opening`` = <= 20 discs on board, ``midgame`` = 21..48, ``endgame`` > 48.
PHASES = ("opening", "midgame", "endgame")


def phase_of(pos: Position | int) -> str:
    empties = pos.empty_count() if isinstance(pos, Position) else int(pos)
    if empties >= 44:
        return "opening"
    if empties >= 16:
        return "midgame"
    return "endgame"


# --------------------------------------------------------------------------
# Bit masks for the 8x8 fast path
# --------------------------------------------------------------------------

CORNERS = bb._bit(0, 0) | bb._bit(0, 7) | bb._bit(7, 0) | bb._bit(7, 7)

EDGE_MASK = 0
for _i in range(8):
    EDGE_MASK |= bb._bit(0, _i) | bb._bit(7, _i) | bb._bit(_i, 0) | bb._bit(_i, 7)
EDGE_NON_CORNER = EDGE_MASK & ~CORNERS


def _adjacent(x: int) -> int:
    out = 0
    for sh in bb.SHIFTS:
        out |= sh(x)
    return out


@lru_cache(maxsize=400_000)
def _stable_approx(player: int, opp: int) -> int:
    """Iterative sufficient-condition stability (never over-counts).

    A disc is stable when, on every axis, at least one of its two rays is
    blocked immediately by the edge or by an already-stable own disc.
    """
    stable = player & CORNERS
    if not stable:
        return 0
    occupied = player | opp
    for _ in range(8):
        grew = False
        cand = player & ~stable
        if not cand:
            break
        for i in range(64):
            bit = 1 << i
            if not (cand & bit):
                continue
            row, col = divmod(i, 8)
            ok = True
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1),
                           (-1, -1), (1, 1), (-1, 1), (1, -1)):
                blocked = False
                r, c = row + dr, col + dc
                if not (0 <= r < 8 and 0 <= c < 8):
                    blocked = True
                else:
                    nb = 1 << (r * 8 + c)
                    if (stable & nb) or not (occupied & nb):
                        blocked = True
                if blocked:
                    continue
                # ray continues; stable only if the axis is blocked further out
                # by a stable own disc before the edge
                while 0 <= r < 8 and 0 <= c < 8:
                    nb = 1 << (r * 8 + c)
                    if stable & nb:
                        blocked = True
                        break
                    if not (occupied & nb):
                        break
                    r += dr
                    c += dc
                if not blocked:
                    ok = False
                    break
            if ok:
                stable |= bit
                grew = True
        if not grew:
            break
    return stable


def _parity(empties: int) -> float:
    # the side to move plays last when the number of empty cells is odd
    return 1.0 if empties % 2 == 1 else -1.0


def features_bb(player: int, opp: int, *, with_stability: bool = True) -> list[float]:
    """Feature vector for an 8x8 bitboard position, from ``player``'s view."""
    my_moves = bb.moves(player, opp)
    op_moves = bb.moves(opp, player)
    empty = ~(player | opp) & bb.FULL
    adj_empty = _adjacent(empty)

    pot_own = (empty & _adjacent(player)).bit_count()
    pot_opp = (empty & _adjacent(opp)).bit_count()

    if with_stability:
        stab_p = _stable_approx(player, opp).bit_count()
        stab_o = _stable_approx(opp, player).bit_count()
    else:
        stab_p = stab_o = 0

    return [
        (player.bit_count() - opp.bit_count()) / 64.0,
        my_moves.bit_count() / 20.0,
        op_moves.bit_count() / 20.0,
        pot_own / 20.0,
        pot_opp / 20.0,
        (player & CORNERS).bit_count() / 4.0,
        (opp & CORNERS).bit_count() / 4.0,
        (player & EDGE_NON_CORNER).bit_count() / 24.0,
        (opp & EDGE_NON_CORNER).bit_count() / 24.0,
        (player & adj_empty).bit_count() / 32.0,
        (opp & adj_empty).bit_count() / 32.0,
        stab_p / 32.0,
        stab_o / 32.0,
        _parity(empty.bit_count()),
    ]


def features_ref(pos: Position, player: int) -> list[float]:
    """Reference implementation for any board size (slower, obvious)."""
    size = pos.size
    n = size * size
    opp = WHITE if player == BLACK else BLACK
    cells = pos.cells
    own_n = cells.count(player)
    opp_n = cells.count(opp)
    empty = [i for i in range(n) if cells[i] == 0]

    def neighbours(idx: int) -> list[int]:
        r, c = divmod(idx, size)
        out = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                rr, cc = r + dr, c + dc
                if 0 <= rr < size and 0 <= cc < size:
                    out.append(rr * size + cc)
        return out

    my_moves = len(pos.legal_moves())
    other = Position(size=size, cells=cells, to_move=opp)
    op_moves = len(other.legal_moves())

    adj_empty = set()
    for e in empty:
        adj_empty.update(neighbours(e))

    pot_own = sum(1 for i in adj_empty if cells[i] == 0 and any(cells[j] == player for j in neighbours(i)))
    pot_opp = sum(1 for i in adj_empty if cells[i] == 0 and any(cells[j] == opp for j in neighbours(i)))

    def corner_count(p: int) -> int:
        return sum(1 for i in (0, size - 1, n - size, n - 1) if cells[i] == p)

    def edge_count(p: int) -> int:
        idx = set()
        for k in range(size):
            idx.update({k, (size - 1) * size + k, k * size, k * size + size - 1})
        corners = {0, size - 1, n - size, n - 1}
        return sum(1 for i in idx - corners if cells[i] == p)

    frontier_own = sum(1 for i in range(n) if cells[i] == player and i in adj_empty)
    frontier_opp = sum(1 for i in range(n) if cells[i] == opp and i in adj_empty)

    return [
        (own_n - opp_n) / float(n),
        my_moves / 20.0,
        op_moves / 20.0,
        pot_own / 20.0,
        pot_opp / 20.0,
        corner_count(player) / 4.0,
        corner_count(opp) / 4.0,
        edge_count(player) / 24.0,
        edge_count(opp) / 24.0,
        frontier_own / 32.0,
        frontier_opp / 32.0,
        0.0,   # stability is only approximated on 8x8
        0.0,
        _parity(len(empty)),
    ]


@dataclass(frozen=True)
class Evaluator:
    """Weight vector + per-phase scaling."""

    weights: Mapping[str, float]
    phase_scale: Mapping[str, Mapping[str, float]] | None = None

    def score(self, feats: list[float], phase: str = "midgame") -> float:
        w = self.weights
        total = 0.0
        scale = self.phase_scale.get(phase, {}) if self.phase_scale else {}
        for name, value in zip(FEATURE_NAMES, feats):
            base = w.get(name, 0.0)
            if base:
                total += base * scale.get(name, 1.0) * value
        return total

    @staticmethod
    def from_dict(d: Mapping[str, float]) -> "Evaluator":
        return Evaluator(weights=dict(d))


#: Terms whose sign depends on which side of the objective you want.
OWNERSHIP_TERMS = frozenset({
    "disc_diff",
    "corners_own", "corners_opp",
    "edges_own", "edges_opp",
    "frontier_own", "frontier_opp",
    "stability_own", "stability_opp",
})


def flip_objective_weights(weights: Mapping[str, float]) -> dict[str, float]:
    """Return a weight vector for the *opposite* objective.

    Flipping the ownership-signed terms turns an Anti-Othello evaluation into a
    classic-Othello evaluation while leaving obligation terms (mobility,
    potential mobility, parity) untouched — they mean the same thing in both
    games.
    """
    return {
        k: (-v if k in OWNERSHIP_TERMS else v)
        for k, v in weights.items()
    }


#: A second reference vector, used by the fixed-depth experiment in
#: ``scripts/research_experiments.py`` so depth is the only variable.
MINIMAX_LIKE_WEIGHTS: dict[str, float] = {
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


def default_evaluator() -> Evaluator:
    return Evaluator(weights=dict(DEFAULT_WEIGHTS))


def score_bb(
    player: int,
    opp: int,
    weights: Mapping[str, float],
    *,
    with_stability: bool = False,
) -> float:
    """Evaluate a bitboard position from ``player``'s point of view.

    ``with_stability=False`` (the default) is the fast path used inside search:
    it skips the O(64*8) stability approximation.
    """
    feats = features_bb(player, opp, with_stability=with_stability)
    total = 0.0
    for name, value in zip(FEATURE_NAMES, feats):
        w = weights.get(name)
        if w:
            total += w * value
    return total
