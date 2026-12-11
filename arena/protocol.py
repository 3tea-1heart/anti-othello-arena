"""Language-agnostic bot protocol (JSON Lines over stdin/stdout).

Design rules
------------
* One long-running process per bot per game — no restart per move.
* Exactly one JSON object per line, UTF-8, no BOM, no extra whitespace needed.
* ``stdout`` carries protocol traffic only; debug output belongs on ``stderr``.
* The referee never trusts anything the bot says about the board or the score.
* If a bot has no legal move it must **not** invent one: the referee passes for it.

Message flow
------------
::

    referee                         bot
       |  -- hello ----------------->  |
       |  <---------------- hello ---  |
       |  -- init  ---------------->   |
       |  <---------------- ready ---  |
       |  -- move  ---------------->   |   (repeat)
       |  <---------------- move  ---  |
       |  -- end   ---------------->   |
       |  <---------------- bye -----  |

Protocol version: 1
"""

from __future__ import annotations

import json
from typing import Any, Iterable

PROTOCOL_VERSION = 1

# message types
HELLO = "hello"
INIT = "init"
READY = "ready"
MOVE = "move"
END = "end"
BYE = "bye"
ERROR = "error"
LOG = "log"

#: maximum bytes accepted for a single stdout line
MAX_LINE_BYTES = 64 * 1024
#: maximum bytes of stderr kept for diagnostics
MAX_STDERR_BYTES = 8 * 1024

BOARD_CHARS = {0: ".", 1: "B", 2: "W", 3: "#"}


class ProtocolError(Exception):
    """Raised when a bot sends something the protocol does not allow."""


def encode(msg: dict[str, Any]) -> str:
    return json.dumps(msg, separators=(",", ":"), ensure_ascii=False)


def decode(line: str) -> dict[str, Any]:
    line = line.strip()
    if not line:
        raise ProtocolError("empty line")
    if len(line.encode("utf-8")) > MAX_LINE_BYTES:
        raise ProtocolError("line too long")
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"invalid JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise ProtocolError("message must be a JSON object")
    if "type" not in obj:
        raise ProtocolError("message is missing 'type'")
    return obj


def board_rows(cells: Iterable[int], size: int) -> list[str]:
    cells = list(cells)
    return [
        "".join(BOARD_CHARS[cells[r * size + c]] for c in range(size))
        for r in range(size)
    ]


def parse_move(msg: dict[str, Any], size: int = 8) -> tuple[int, int]:
    """Extract ``(row, col)`` from a bot move message.

    Accepts the canonical ``{"row": r, "col": c}`` plus two tolerated forms
    (``"move": [r, c]`` and ``"index": i``) so that hand-written bots are less
    likely to fail on a formatting detail.  Everything else is a protocol error.
    """
    if "row" in msg and "col" in msg:
        try:
            return int(msg["row"]), int(msg["col"])
        except (TypeError, ValueError) as exc:
            raise ProtocolError("row/col must be integers") from exc
    if "move" in msg:
        mv = msg["move"]
        if isinstance(mv, (list, tuple)) and len(mv) == 2:
            try:
                return int(mv[0]), int(mv[1])
            except (TypeError, ValueError) as exc:
                raise ProtocolError("move must be [row, col] integers") from exc
        raise ProtocolError("move must be [row, col]")
    if "index" in msg:
        try:
            idx = int(msg["index"])
        except (TypeError, ValueError) as exc:
            raise ProtocolError("index must be an integer") from exc
        if idx < 0 or idx >= size * size:
            raise ProtocolError("index out of range")
        return divmod(idx, size)
    raise ProtocolError("move message needs row/col, move or index")


def move_message(row: int, col: int) -> dict[str, Any]:
    return {"type": MOVE, "row": int(row), "col": int(col)}


def hello_message(name: str, version: str = "1.0", **extra: Any) -> dict[str, Any]:
    msg = {"type": HELLO, "protocol": PROTOCOL_VERSION, "name": name, "version": version}
    msg.update(extra)
    return msg


def state_payload(
    *,
    game_id: str,
    rules: dict[str, Any],
    size: int,
    cells: Iterable[int],
    you: int,
    to_move: int,
    move_no: int,
    legal: list[tuple[int, int]],
    budget_move_ms: int,
    budget_total_ms: int,
    remaining_ms: int,
    objective: dict[str, Any],
    history: list[dict[str, Any]],
    seed: int,
) -> dict[str, Any]:
    return {
        "type": MOVE,
        "game_id": game_id,
        "rules": rules,
        "board": {"size": size, "rows": board_rows(cells, size)},
        "you": you,
        "to_move": to_move,
        "move_no": move_no,
        "legal_moves": [[r, c] for r, c in legal],
        "budget": {
            "move_ms": budget_move_ms,
            "total_ms": budget_total_ms,
            "remaining_ms": remaining_ms,
        },
        "objective": objective,
        "history": history,
        "seed": seed,
    }
