"""Anti-Othello Arena — reference game engine.

This module is the *readable, obviously-correct* implementation.  It works for
any square board size and is the authority used to cross-validate the fast
bitboard engine.

Board encoding
--------------
``cells`` is a flat ``bytearray`` of length ``size * size``, index = row * size + col.

    0 = empty
    1 = BLACK
    2 = WHITE
    3 = WALL (obstacle, never flippable, never playable)

Coordinates in the protocol are 0-based ``(row, col)`` with row 0 at the top.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Iterator, Sequence

BLACK = 1
WHITE = 2
EMPTY = 0
WALL = 3

DIRECTIONS: tuple[tuple[int, int], ...] = (
    (-1, -1), (-1, 0), (-1, 1),
    (0, -1), (0, 1),
    (1, -1), (1, 0), (1, 1),
)


def opponent(player: int) -> int:
    return WHITE if player == BLACK else BLACK


def initial_cells(size: int = 8) -> bytearray:
    """Classic four-disc Othello opening, scaled for any even board >= 4."""
    if size < 4 or size % 2 != 0:
        raise ValueError("board size must be an even integer >= 4")
    cells = bytearray(size * size)
    a = size // 2 - 1
    b = size // 2
    cells[a * size + a] = WHITE
    cells[b * size + b] = WHITE
    cells[a * size + b] = BLACK
    cells[b * size + a] = BLACK
    return cells


@dataclass(frozen=True)
class Position:
    """An immutable position.  ``to_move`` is always a side that *may* pass."""

    size: int
    cells: bytes
    to_move: int = BLACK
    passes: int = 0
    move_no: int = 0

    # ---------------------------------------------------------------- basics
    @staticmethod
    def start(size: int = 8, to_move: int = BLACK) -> "Position":
        return Position(size=size, cells=bytes(initial_cells(size)), to_move=to_move)

    @staticmethod
    def from_cells(size: int, cells: Sequence[int], to_move: int = BLACK) -> "Position":
        if len(cells) != size * size:
            raise ValueError("cell count does not match board size")
        return Position(size=size, cells=bytes(cells), to_move=to_move)

    def index(self, row: int, col: int) -> int:
        return row * self.size + col

    def rc(self, idx: int) -> tuple[int, int]:
        return divmod(idx, self.size)

    def at(self, row: int, col: int) -> int:
        return self.cells[row * self.size + col]

    def counts(self) -> tuple[int, int]:
        """(black, white) disc counts."""
        b = self.cells.count(BLACK)
        w = self.cells.count(WHITE)
        return b, w

    def empty_count(self) -> int:
        return self.cells.count(EMPTY)

    def disc_difference(self, player: int) -> int:
        b, w = self.counts()
        return (b - w) if player == BLACK else (w - b)

    # ------------------------------------------------------------- flipping
    def _flips_in_dir(self, idx: int, dr: int, dc: int, player: int) -> list[int]:
        size = self.size
        row, col = divmod(idx, size)
        opp = opponent(player)
        out: list[int] = []
        r, c = row + dr, col + dc
        while 0 <= r < size and 0 <= c < size:
            v = self.cells[r * size + c]
            if v == opp:
                out.append(r * size + c)
            elif v == player:
                return out
            else:  # empty or wall terminates the ray
                return []
            r += dr
            c += dc
        return []

    def flips(self, idx: int) -> list[int]:
        """All discs flipped by playing ``idx`` for the side to move."""
        if self.cells[idx] != EMPTY:
            return []
        player = self.to_move
        out: list[int] = []
        row, col = divmod(idx, self.size)
        for dr, dc in DIRECTIONS:
            out.extend(self._flips_in_dir(idx, dr, dc, player))
        return out

    def is_legal(self, idx: int) -> bool:
        if idx < 0 or idx >= self.size * self.size:
            return False
        if self.cells[idx] != EMPTY:
            return False
        player = self.to_move
        size = self.size
        row, col = divmod(idx, size)
        for dr, dc in DIRECTIONS:
            r, c = row + dr, col + dc
            seen = 0
            while 0 <= r < size and 0 <= c < size:
                v = self.cells[r * size + c]
                if v == opponent(player):
                    seen += 1
                elif v == player:
                    if seen:
                        return True
                    break
                else:
                    break
                r += dr
                c += dc
        return False

    def legal_moves(self) -> list[int]:
        n = self.size * self.size
        cells = self.cells
        player = self.to_move
        opp = opponent(player)
        size = self.size
        moves: list[int] = []
        for idx in range(n):
            if cells[idx] != EMPTY:
                continue
            row, col = divmod(idx, size)
            found = False
            for dr, dc in DIRECTIONS:
                r, c = row + dr, col + dc
                seen = 0
                while 0 <= r < size and 0 <= c < size:
                    v = cells[r * size + c]
                    if v == opp:
                        seen += 1
                    elif v == player:
                        if seen:
                            found = True
                        break
                    else:
                        break
                    r += dr
                    c += dc
                if found:
                    break
            if found:
                moves.append(idx)
        return moves

    # ---------------------------------------------------------- transitions
    def play(self, idx: int) -> tuple["Position", list[int]]:
        """Play ``idx``.  Returns the successor position and the flipped discs.

        Pass handling: if the opponent has no legal reply the turn stays with
        the same player and ``passes`` increments.
        """
        flipped = self.flips(idx)
        if not flipped:
            raise ValueError(f"illegal move {idx}")
        cells = bytearray(self.cells)
        cells[idx] = self.to_move
        for f in flipped:
            cells[f] = self.to_move
        nxt = opponent(self.to_move)
        nxt_pos = Position(
            size=self.size,
            cells=bytes(cells),
            to_move=nxt,
            passes=0,
            move_no=self.move_no + 1,
        )
        if not nxt_pos.legal_moves():
            # opponent must pass
            nxt_pos = Position(
                size=self.size,
                cells=bytes(cells),
                to_move=self.to_move,
                passes=self.passes + 1,
                move_no=self.move_no + 1,
            )
        return nxt_pos, flipped

    def play_rc(self, row: int, col: int) -> tuple["Position", list[int]]:
        return self.play(self.index(row, col))

    def is_terminal(self) -> bool:
        if self.empty_count() == 0:
            return True
        if self.legal_moves():
            return False
        # no move for the side to move: terminal only if the other side is
        # stuck as well (otherwise the referee would have passed the turn)
        other = Position(
            size=self.size, cells=self.cells, to_move=opponent(self.to_move),
            passes=self.passes, move_no=self.move_no,
        )
        return not other.legal_moves()

    # ----------------------------------------------------------- (de)serial
    def to_key(self) -> str:
        """Compact text form: ``size/tomove/passes/moveno/cells``."""
        sym = {EMPTY: ".", BLACK: "x", WHITE: "o", WALL: "#"}
        return f"{self.size}/{self.to_move}/{self.passes}/{self.move_no}/" + "".join(
            sym[c] for c in self.cells
        )

    @staticmethod
    def from_key(key: str) -> "Position":
        size_s, tm_s, ps_s, mn_s, body = key.split("/")
        inv = {".": EMPTY, "x": BLACK, "o": WHITE, "#": WALL}
        return Position(
            size=int(size_s),
            cells=bytes(inv[ch] for ch in body),
            to_move=int(tm_s),
            passes=int(ps_s),
            move_no=int(mn_s),
        )

    def to_rows(self) -> list[list[str]]:
        sym = {EMPTY: ".", BLACK: "B", WHITE: "W", WALL: "#"}
        return [
            [sym[self.cells[r * self.size + c]] for c in range(self.size)]
            for r in range(self.size)
        ]

    def __str__(self) -> str:
        header = "   " + " ".join(str(c) for c in range(self.size))
        rows = [header]
        for r, line in enumerate(self.to_rows()):
            rows.append(f"{r:2d} " + " ".join(line))
        b, w = self.counts()
        rows.append(f"black={b} white={w} to_move={'B' if self.to_move == BLACK else 'W'}")
        return "\n".join(rows)


@dataclass
class GameRecord:
    """A complete, replayable game.  Produced by the referee, never by a bot."""

    rules_id: str
    size: int
    initial_key: str
    black_bot: str
    white_bot: str
    seed: int
    moves: list[int] = field(default_factory=list)
    movers: list[int] = field(default_factory=list)
    times_ms: list[float] = field(default_factory=list)
    final_key: str = ""
    black_count: int = 0
    white_count: int = 0
    winner: int = 0  # 0 draw, 1 black, 2 white
    reason: str = "normal"  # normal | no_moves | timeout | illegal | crash | protocol
    violations: list[str] = field(default_factory=list)
    engine_version: str = "1.0"
    created_at: str = ""

    def to_dict(self) -> dict:
        return {
            "rules_id": self.rules_id,
            "size": self.size,
            "initial_key": self.initial_key,
            "black_bot": self.black_bot,
            "white_bot": self.white_bot,
            "seed": self.seed,
            "moves": list(self.moves),
            "movers": list(self.movers),
            "times_ms": [round(t, 3) for t in self.times_ms],
            "final_key": self.final_key,
            "black_count": self.black_count,
            "white_count": self.white_count,
            "winner": self.winner,
            "reason": self.reason,
            "violations": list(self.violations),
            "engine_version": self.engine_version,
            "created_at": self.created_at,
        }


def replay_moves(initial: Position, moves: Iterable[int]) -> list[Position]:
    """Replay a move list, returning the position after each ply (index 0 = start)."""
    states = [initial]
    pos = initial
    for mv in moves:
        pos, _ = pos.play(mv)
        states.append(pos)
    return states
