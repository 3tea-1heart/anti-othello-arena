"""Random opening generation and board symmetry transforms."""

from __future__ import annotations

import hashlib
import random
from typing import Iterable

from .core import BLACK, Position


# --------------------------------------------------------------------------
# Openings
# --------------------------------------------------------------------------

def generate_opening(
    size: int = 8,
    plies: int = 4,
    seed: int = 0,
    *,
    to_move: int = BLACK,
    max_attempts: int = 64,
) -> Position:
    """Play ``plies`` uniformly random legal moves from the classic start.

    Deterministic for a given ``(size, plies, seed)``.  The result is a legal
    position with a known provenance, so an opening can always be re-derived
    and audited.
    """
    rng = random.Random((seed << 8) ^ (size << 3) ^ plies)
    pos = Position.start(size, to_move=to_move)
    for _ in range(plies):
        moves = pos.legal_moves()
        if not moves:
            break
        pos, _ = pos.play(rng.choice(moves))
    return pos


def opening_id(pos: Position, plies: int) -> str:
    """Stable short id for an opening position."""
    h = hashlib.sha1(pos.to_key().encode()).hexdigest()[:10]
    return f"o{plies}-{h}"


def opening_pool(
    size: int = 8,
    plies: int = 4,
    count: int = 16,
    seed_base: int = 1000,
) -> list[Position]:
    """A deterministic pool of distinct openings."""
    seen: set[str] = set()
    out: list[Position] = []
    seed = seed_base
    guard = 0
    while len(out) < count and guard < count * 50:
        pos = generate_opening(size, plies, seed)
        key = pos.to_key()
        if key not in seen:
            seen.add(key)
            out.append(pos)
        seed += 1
        guard += 1
    return out


def standard_opening(size: int = 8) -> Position:
    return Position.start(size)


# --------------------------------------------------------------------------
# Symmetry (dihedral group D4) — used for training-set augmentation and for
# de-duplicating openings that are reflections of each other.
# --------------------------------------------------------------------------

def _transform_index(idx: int, size: int, kind: str) -> int:
    r, c = divmod(idx, size)
    last = size - 1
    if kind == "identity":
        nr, nc = r, c
    elif kind == "rot90":
        nr, nc = c, last - r
    elif kind == "rot180":
        nr, nc = last - r, last - c
    elif kind == "rot270":
        nr, nc = last - c, r
    elif kind == "flip_h":
        nr, nc = r, last - c
    elif kind == "flip_v":
        nr, nc = last - r, c
    elif kind == "transpose":
        nr, nc = c, r
    elif kind == "anti_transpose":
        nr, nc = last - c, last - r
    else:  # pragma: no cover
        raise ValueError(kind)
    return nr * size + nc


TRANSFORMS = (
    "identity", "rot90", "rot180", "rot270",
    "flip_h", "flip_v", "transpose", "anti_transpose",
)


def transform_position(pos: Position, kind: str) -> Position:
    size = pos.size
    cells = bytearray(size * size)
    for idx, v in enumerate(pos.cells):
        cells[_transform_index(idx, size, kind)] = v
    return Position(size=size, cells=bytes(cells), to_move=pos.to_move,
                    passes=pos.passes, move_no=pos.move_no)


def transform_move(idx: int, size: int, kind: str) -> int:
    return _transform_index(idx, size, kind)


def transform_moves(moves: Iterable[int], size: int, kind: str) -> list[int]:
    return [_transform_index(m, size, kind) for m in moves]


def canonical_key(pos: Position) -> str:
    """Smallest key among all 8 symmetries — used to dedupe openings."""
    keys = [transform_position(pos, k).to_key() for k in TRANSFORMS]
    return min(keys)
