"""Anti-Othello Arena — Python bot SDK.

The protocol is JSON Lines over stdin/stdout.  This module hides the plumbing so
a bot is just a function from a state object to a move.

    from anti_othello_bot import run, State

    def choose(state: State) -> tuple[int, int]:
        return state.legal[0]

    if __name__ == "__main__":
        run(choose, name="my-bot", version="1.0")

Rules of the channel
--------------------
* one JSON object per line, UTF-8
* ``stdout`` is protocol-only — use :func:`log` for debug output, which goes to
  ``stderr``
* never invent a move when ``state.legal`` is empty; the referee passes for you
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

PROTOCOL_VERSION = 1
EMPTY, BLACK, WHITE, WALL = 0, 1, 2, 3


def log(*args: Any) -> None:
    """Debug output.  Always stderr — stdout is the protocol channel."""
    print(*args, file=sys.stderr, flush=True)


@dataclass
class State:
    """One decision point, decoded from the referee's message."""

    game_id: str
    size: int
    rows: list[str]
    you: int
    to_move: int
    move_no: int
    legal: list[tuple[int, int]]
    move_ms: int
    total_ms: int
    remaining_ms: int
    objective: dict[str, Any]
    seed: int
    history: list[dict[str, Any]] = field(default_factory=list)
    rules: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------- helpers
    def cell(self, row: int, col: int) -> str:
        return self.rows[row][col]

    def counts(self) -> tuple[int, int]:
        black = sum(row.count("B") for row in self.rows)
        white = sum(row.count("W") for row in self.rows)
        return black, white

    def own_count(self) -> int:
        b, w = self.counts()
        return b if self.you == BLACK else w

    def opp_count(self) -> int:
        b, w = self.counts()
        return w if self.you == BLACK else b

    def opponent(self) -> int:
        return WHITE if self.you == BLACK else BLACK

    @property
    def mode(self) -> str:
        return self.objective.get("objective", "anti")

    def target(self) -> int | None:
        return self.objective.get("target")

    @staticmethod
    def from_message(msg: dict[str, Any]) -> "State":
        board = msg.get("board", {})
        budget = msg.get("budget", {})
        return State(
            game_id=msg.get("game_id", ""),
            size=int(board.get("size", msg.get("size", 8))),
            rows=list(board.get("rows", [])),
            you=int(msg.get("you", 1)),
            to_move=int(msg.get("to_move", 1)),
            move_no=int(msg.get("move_no", 0)),
            legal=[(int(r), int(c)) for r, c in msg.get("legal_moves", [])],
            move_ms=int(budget.get("move_ms", 1000)),
            total_ms=int(budget.get("total_ms", 120_000)),
            remaining_ms=int(budget.get("remaining_ms", 120_000)),
            objective=dict(msg.get("objective", {})),
            seed=int(msg.get("seed", 0)),
            history=list(msg.get("history", [])),
            rules=dict(msg.get("rules", {})),
            raw=msg,
        )


MoveFn = Callable[[State], "tuple[int, int] | int | Sequence[int]"]
InitFn = Callable[[dict[str, Any]], None]
EndFn = Callable[[dict[str, Any]], None]


def _emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def run(
    choose: MoveFn,
    *,
    name: str = "python-bot",
    version: str = "1.0",
    on_init: InitFn | None = None,
    on_end: EndFn | None = None,
) -> None:
    """Main loop.  Returns when the referee says goodbye or closes the pipe."""
    _emit({"type": "hello", "protocol": PROTOCOL_VERSION, "name": name, "version": version})

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            log("bad JSON from referee:", line[:200])
            continue

        kind = msg.get("type")
        if kind == "hello":
            continue
        if kind == "init":
            if on_init:
                on_init(msg)
            _emit({"type": "ready"})
            continue
        if kind == "move":
            state = State.from_message(msg)
            if not state.legal:
                # The referee never asks for a move with no legal options, but a
                # defensive bot should still say something well-formed.
                log("no legal moves offered; replying with a null move")
                _emit({"type": "move", "row": -1, "col": -1})
                continue
            try:
                mv = choose(state)
            except Exception as exc:  # noqa: BLE001 - never crash the process
                log("choose() failed:", repr(exc))
                mv = state.legal[0]
            if isinstance(mv, int):
                row, col = divmod(mv, state.size)
            else:
                row, col = int(mv[0]), int(mv[1])
            _emit({"type": "move", "row": row, "col": col})
            continue
        if kind == "end":
            if on_end:
                on_end(msg.get("result", {}))
            _emit({"type": "bye"})
            return
        log("unknown message type:", kind)


# ---------------------------------------------------------------------------
# A tiny board helper so examples do not have to reimplement the rules
# ---------------------------------------------------------------------------

DIRS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


def flips(rows: Sequence[str], row: int, col: int, player: str) -> list[tuple[int, int]]:
    """Discs flipped by ``player`` ('B' or 'W') playing (row, col)."""
    size = len(rows)
    opp = "W" if player == "B" else "B"
    if not (0 <= row < size and 0 <= col < size) or rows[row][col] != ".":
        return []
    out: list[tuple[int, int]] = []
    for dr, dc in DIRS:
        ray: list[tuple[int, int]] = []
        r, c = row + dr, col + dc
        while 0 <= r < size and 0 <= c < size:
            v = rows[r][c]
            if v == opp:
                ray.append((r, c))
            elif v == player:
                out.extend(ray)
                break
            else:
                break
            r += dr
            c += dc
    return out
