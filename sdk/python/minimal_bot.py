"""Minimal but real Anti-Othello bot — the starting point for submissions.

Strategy: one ply, minimise your own disc count, break ties by giving the
opponent more legal moves.  It is weak on purpose: it is the smallest thing that
plays legally, so you can measure your improvements against it.

Run it against the official bots:

    arena validate --bot sdk/python
    arena register --bot sdk/python        # copies it into bots/community/
    arena play --black random --white python-minimal --allow-untrusted

(``sdk/python/bot.json`` points at this file, so the SDK directory is itself a
valid bot directory.  It lives outside ``bots/`` so it is not auto-discovered
until you register it.)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from anti_othello_bot import State, flips, log, run  # noqa: E402


def count_after(rows: list[str], row: int, col: int, player: str) -> tuple[int, int]:
    """(own discs, opponent legal moves) after playing (row, col)."""
    grid = [list(r) for r in rows]
    player_ch = "B" if player == 1 else "W"
    opp_ch = "W" if player_ch == "B" else "B"
    grid[row][col] = player_ch
    for r, c in flips(rows, row, col, player_ch):
        grid[r][c] = player_ch
    flat = ["".join(r) for r in grid]
    own = sum(r.count(player_ch) for r in flat)
    opp_moves = 0
    for r in range(len(flat)):
        for c in range(len(flat)):
            if flat[r][c] == "." and flips(flat, r, c, opp_ch):
                opp_moves += 1
    return own, opp_moves


def choose(state: State) -> tuple[int, int]:
    best = state.legal[0]
    best_key: tuple[int, int] | None = None
    for row, col in state.legal:
        own, opp_moves = count_after(state.rows, row, col, state.you)
        key = (own, -opp_moves)
        if best_key is None or key < best_key:
            best, best_key = (row, col), key
    return best


if __name__ == "__main__":
    log("python-minimal starting; debug output belongs here, not on stdout")
    run(choose, name="python-minimal", version="1.0.0")
