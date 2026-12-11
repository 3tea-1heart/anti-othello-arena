"""8x8 bitboard engine — fast path used by search bots.

Two 64-bit integers hold the black and white discs.  Bit ``i`` corresponds to
``row = i // 8``, ``col = i % 8`` — the same index convention as the reference
engine, so the two can be cross-validated index by index.

The bitboard engine only supports 8x8.  Everything else falls back to
``engine.core``.  A random-position + full-game differential test lives in
``tests/test_bitboard_equivalence.py``.
"""

from __future__ import annotations

from .core import BLACK, WHITE, Position

FULL = 0xFFFFFFFFFFFFFFFF

# Column masks
NOT_LEFT = 0xFEFEFEFEFEFEFEFE   # clears column 0
NOT_RIGHT = 0x7F7F7F7F7F7F7F7F  # clears column 7

START_BLACK = (1 << 28) | (1 << 35)  # d4=27? see below
START_WHITE = 0


def _bit(row: int, col: int) -> int:
    return 1 << (row * 8 + col)


# Classic opening on an 8x8 board: white d4/e5, black e4/d5 (row-major)
# d4 = row3 col3 = 27, e4 = row3 col4 = 28, d5 = row4 col3 = 35, e5 = row4 col4 = 36
START_BLACK = _bit(3, 4) | _bit(4, 3)
START_WHITE = _bit(3, 3) | _bit(4, 4)


def _e(x: int) -> int:
    return (x & NOT_RIGHT) << 1


def _w(x: int) -> int:
    return (x & NOT_LEFT) >> 1


def _n(x: int) -> int:
    return (x << 8) & FULL


def _s(x: int) -> int:
    return x >> 8


def _ne(x: int) -> int:
    return ((x & NOT_RIGHT) << 9) & FULL


def _nw(x: int) -> int:
    return ((x & NOT_LEFT) << 7) & FULL


def _se(x: int) -> int:
    return (x & NOT_RIGHT) >> 7


def _sw(x: int) -> int:
    return (x & NOT_LEFT) >> 9


SHIFTS = (_e, _w, _n, _s, _ne, _nw, _se, _sw)


def moves(player: int, opp: int) -> int:
    """Bitmask of legal moves for ``player``."""
    empty = ~(player | opp) & FULL
    out = 0
    for sh in SHIFTS:
        t = sh(player) & opp
        t |= sh(t) & opp
        t |= sh(t) & opp
        t |= sh(t) & opp
        t |= sh(t) & opp
        t |= sh(t) & opp
        out |= sh(t) & empty
    return out


def flips(player: int, opp: int, move: int) -> int:
    """Bitmask of discs flipped by ``move``."""
    out = 0
    for sh in SHIFTS:
        t = 0
        x = sh(move) & opp
        while x:
            t |= x
            x = sh(x) & opp
        if sh(t) & player:
            out |= t
    return out


def apply_move(player: int, opp: int, move: int) -> tuple[int, int]:
    """Return (new_player_bits, new_opp_bits) with the mover as ``player``."""
    f = flips(player, opp, move)
    p = player | move | f
    o = opp & ~f
    return p, o


def popcount(x: int) -> int:
    return x.bit_count()


def to_position(p: int, o: int, to_move: int = BLACK) -> Position:
    cells = bytearray(64)
    for i in range(64):
        bit = 1 << i
        if p & bit:
            cells[i] = BLACK
        elif o & bit:
            cells[i] = WHITE
    return Position(size=8, cells=bytes(cells), to_move=to_move)


def from_position(pos: Position) -> tuple[int, int]:
    if pos.size != 8:
        raise ValueError("bitboard engine supports 8x8 only")
    p = o = 0
    for i, v in enumerate(pos.cells):
        if v == BLACK:
            p |= 1 << i
        elif v == WHITE:
            o |= 1 << i
    return p, o


def initial() -> tuple[int, int]:
    return START_BLACK, START_WHITE


class BBPosition:
    """Thin mutable wrapper so bots can share a clean interface."""

    __slots__ = ("player", "opp", "to_move", "passes", "move_no")

    def __init__(self, player: int, opp: int, to_move: int = BLACK,
                 passes: int = 0, move_no: int = 0) -> None:
        self.player = player      # discs of the side to move
        self.opp = opp            # discs of the other side
        self.to_move = to_move
        self.passes = passes
        self.move_no = move_no

    @staticmethod
    def start() -> "BBPosition":
        p, o = initial()
        return BBPosition(p, o, BLACK)

    @staticmethod
    def from_position(pos: Position) -> "BBPosition":
        p, o = from_position(pos)
        if pos.to_move == WHITE:
            p, o = o, p
        return BBPosition(p, o, pos.to_move, pos.passes, pos.move_no)

    def to_position(self) -> Position:
        pos = (
            to_position(self.player, self.opp, BLACK)
            if self.to_move == BLACK
            else to_position(self.opp, self.player, WHITE)
        )
        return Position(
            size=8,
            cells=pos.cells,
            to_move=self.to_move,
            passes=self.passes,
            move_no=self.move_no,
        )

    def legal_mask(self) -> int:
        return moves(self.player, self.opp)

    def legal_moves(self) -> list[int]:
        m = moves(self.player, self.opp)
        out = []
        while m:
            low = m & -m
            out.append(low.bit_length() - 1)
            m ^= low
        return out

    def is_legal(self, idx: int) -> bool:
        return bool(moves(self.player, self.opp) & (1 << idx))

    def play(self, idx: int) -> "BBPosition":
        """Apply ``idx``; handles the pass rule."""
        p, o = apply_move(self.player, self.opp, 1 << idx)
        # after the move the opponent is to move
        if moves(o, p):
            return BBPosition(o, p, self.to_move ^ 3, 0, self.move_no + 1)
        # opponent must pass; same player moves again
        if moves(p, o):
            return BBPosition(p, o, self.to_move, self.passes + 1, self.move_no + 1)
        return BBPosition(p, o, self.to_move, self.passes + 1, self.move_no + 1)

    def counts(self) -> tuple[int, int]:
        """(black, white) disc counts."""
        if self.to_move == BLACK:
            return popcount(self.player), popcount(self.opp)
        return popcount(self.opp), popcount(self.player)

    def empty_count(self) -> int:
        return 64 - popcount(self.player | self.opp)

    def is_terminal(self) -> bool:
        return not moves(self.player, self.opp)

    def own_count(self) -> int:
        return popcount(self.player)

    def opp_count(self) -> int:
        return popcount(self.opp)

    def __str__(self) -> str:
        return str(self.to_position())
