"""Research experiments that back the claims in docs/RESEARCH.md.

Everything here is reproducible: fixed seeds, fixed opponents, fixed openings.
Results are written to ``data/benchmarks/`` as JSON so a reader can re-run and
compare.

    python scripts/research_experiments.py --what all
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from collections import deque
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import bitboard as bb  # noqa: E402
from engine.core import BLACK, WHITE, Position  # noqa: E402
from engine.features import score_bb  # noqa: E402
from engine.openings import generate_opening  # noqa: E402
from engine.rules import RuleSet, default_rulesets  # noqa: E402

from arena.botapi import BotBase, BotState  # noqa: E402
from arena.registry import get_registry  # noqa: E402
from arena.runner import InProcessPlayer, MatchConfig, play_game  # noqa: E402

OUT = ROOT / "data" / "benchmarks"
WIN = 1_000_000.0


# --------------------------------------------------------------------------
# 1. Exhaustive 4x4 analysis
# --------------------------------------------------------------------------

def _exact_4x4_value(start: Position) -> tuple[float, int, int]:
    """Return the exact anti-Othello value from the side to move."""
    if start.size != 4:
        raise ValueError("expected a 4x4 position")
    nodes = 0

    def solve(pos: Position) -> float:
        nonlocal nodes
        nodes += 1
        return cached(pos.cells, pos.to_move)

    @lru_cache(maxsize=None)
    def cached(cells: bytes, player: int) -> float:
        pos = Position(size=4, cells=cells, to_move=player)
        moves = pos.legal_moves()
        if not moves:
            other = WHITE if player == BLACK else BLACK
            passed = Position(size=4, cells=cells, to_move=other)
            if passed.legal_moves():
                return -solve(passed)
            margin = -pos.disc_difference(player)
            return margin + (WIN if margin > 0 else -WIN if margin < 0 else 0)
        best = -2 * WIN
        for move in moves:
            child, _ = pos.play(move)
            value = solve(child)
            # play() skips a forced pass; only negate when the mover changes.
            best = max(best, value if child.to_move == player else -value)
        return best

    score = solve(start)
    states = cached.cache_info().currsize
    cached.cache_clear()
    return score, nodes, states


def solve_4x4() -> dict:
    """Exact game value of the 4x4 anti-Othello start, plus state counts."""
    start = Position.start(4)
    value, nodes, memo_states = _exact_4x4_value(start)

    # reachable state space
    seen = {start.to_key()}
    boards_and_sides = {(start.cells, start.to_move)}
    queue = deque([start])
    by_ply: dict[int, int] = {}
    while queue:
        pos = queue.popleft()
        by_ply[pos.move_no] = by_ply.get(pos.move_no, 0) + 1
        for mv in pos.legal_moves():
            nxt, _ = pos.play(mv)
            key = nxt.to_key()
            if key not in seen:
                seen.add(key)
                boards_and_sides.add((nxt.cells, nxt.to_move))
                queue.append(nxt)

    return {
        "board": "4x4",
        "value_for_black": value,
        "black_wins": value > WIN,
        "margin": abs(value) - WIN if abs(value) > WIN else 0,
        "search_nodes": nodes,
        "memo_states": memo_states,
        "reachable_positions": len(seen),
        "reachable_board_side_pairs": len(boards_and_sides),
        "positions_by_ply": {str(k): v for k, v in sorted(by_ply.items())},
    }


# --------------------------------------------------------------------------
# 2. Search depth study
# --------------------------------------------------------------------------

class FixedDepthBot(BotBase):
    """Negamax with a fixed depth and no clock, for a clean depth comparison."""

    def __init__(self, depth: int) -> None:
        self.depth = depth
        self.nodes = 0

    def choose(self, state: BotState) -> int:
        p, o = bb.from_position(state.position)
        if state.you != BLACK:
            p, o = o, p
        best_mv, best_val = state.legal[0], -WIN * 2
        for mv in state.legal:
            np_, no_ = bb.apply_move(p, o, 1 << mv)
            value = -self._negamax(no_, np_, self.depth - 1, -WIN * 2, WIN * 2)
            if value > best_val:
                best_val, best_mv = value, mv
        return best_mv

    def _negamax(self, p: int, o: int, depth: int, alpha: float, beta: float) -> float:
        self.nodes += 1
        moves = bb.moves(p, o)
        if not moves:
            if not bb.moves(o, p):
                pn, on = p.bit_count(), o.bit_count()
                if pn == on:
                    return 0.0
                return (WIN + (on - pn)) if pn < on else (-WIN - (pn - on))
            return -self._negamax(o, p, depth, -beta, -alpha)
        if depth <= 0:
            from engine.features import MINIMAX_LIKE_WEIGHTS

            return score_bb(p, o, MINIMAX_LIKE_WEIGHTS) * 100.0
        best = -WIN * 2
        mask = moves
        ordered = []
        while mask:
            low = mask & -mask
            mask ^= low
            np_, no_ = bb.apply_move(p, o, low)
            ordered.append((bb.moves(no_, np_).bit_count(), low))
        ordered.sort(reverse=True)
        for _, low in ordered:
            np_, no_ = bb.apply_move(p, o, low)
            value = -self._negamax(no_, np_, depth - 1, -beta, -alpha)
            if value > best:
                best = value
            if value > alpha:
                alpha = value
            if alpha >= beta:
                break
        return best


def depth_study(depths=(1, 2, 3, 4), opponents=("random", "greedy-loser", "positional"),
                games_per_opponent=6, seed=31337) -> dict:
    rules = RuleSet(id="anti-8", name="anti", size=8, mode="anti",
                    time_per_move_ms=5000, time_total_ms=600000)
    reg = get_registry()
    results = []
    for depth in depths:
        total_w = total_d = total_l = 0
        nodes = 0
        t0 = time.perf_counter()
        per_opponent = {}
        for oi, opp in enumerate(opponents):
            spec = reg.get(opp)
            w = d = l = 0
            for gi in range(games_per_opponent):
                opening = generate_opening(8, 4, 2000 + oi * 10 + gi)
                bot = FixedDepthBot(depth)
                mine = InProcessPlayer(bot, f"depth-{depth}", "1")
                other = InProcessPlayer(reg.load_instance(opp), spec.name, spec.version)
                black, white = (mine, other) if gi % 2 == 0 else (other, mine)
                record, _ = play_game(black, white, MatchConfig(rules=rules, seed=seed + gi, opening=opening))
                nodes += bot.nodes
                my_colour = BLACK if gi % 2 == 0 else WHITE
                if record.winner == 0:
                    d += 1
                elif record.winner == my_colour:
                    w += 1
                else:
                    l += 1
            per_opponent[opp] = {"wins": w, "draws": d, "losses": l}
            total_w += w
            total_d += d
            total_l += l
        games = total_w + total_d + total_l
        results.append({
            "depth": depth,
            "games": games,
            "wins": total_w,
            "draws": total_d,
            "losses": total_l,
            "score_rate": round((total_w + 0.5 * total_d) / games, 4),
            "avg_nodes_per_move": round(nodes / max(1, games * 30), 1),
            "per_opponent": per_opponent,
            "elapsed_s": round(time.perf_counter() - t0, 1),
        })
        print(f"  depth {depth}: score {results[-1]['score_rate']:.3f} "
              f"({total_w}W {total_d}D {total_l}L, {results[-1]['elapsed_s']}s)")
    return {"opponents": list(opponents), "games_per_opponent": games_per_opponent,
            "seed": seed, "results": results}


# --------------------------------------------------------------------------
# 3. Greedy dominance check
# --------------------------------------------------------------------------

def greedy_check(games_per_pair: int = 12, seed: int = 909) -> dict:
    """Does naive misere greed dominate? Play it against everything."""
    reg = get_registry()
    rules = RuleSet(id="anti-8", name="anti", size=8, mode="anti",
                    time_per_move_ms=120, time_total_ms=60000)
    opponents = ["random", "greedy-winner", "corner-poison", "mobility-controller", "positional"]
    rows = []
    for opp in opponents:
        spec = reg.get(opp)
        w = d = l = 0
        for gi in range(games_per_pair):
            opening = generate_opening(8, 4, 4000 + gi)
            greedy = InProcessPlayer(reg.load_instance("greedy-loser"), "V1", "1")
            other = InProcessPlayer(reg.load_instance(opp), spec.name, spec.version)
            black, white = (greedy, other) if gi % 2 == 0 else (other, greedy)
            record, _ = play_game(black, white, MatchConfig(rules=rules, seed=seed + gi, opening=opening))
            mine = BLACK if gi % 2 == 0 else WHITE
            if record.winner == 0:
                d += 1
            elif record.winner == mine:
                w += 1
            else:
                l += 1
        n = w + d + l
        rows.append({"opponent": opp, "wins": w, "draws": d, "losses": l,
                     "score_rate": round((w + 0.5 * d) / n, 4)})
        print(f"  greedy-loser vs {opp}: {(w + 0.5 * d) / n:.3f}")
    return {"games_per_pair": games_per_pair, "seed": seed, "rows": rows}


# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--what", default="all", choices=["all", "4x4", "depth", "greedy"])
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    if args.what in ("all", "4x4"):
        print("solving 4x4 exhaustively…")
        data = solve_4x4()
        (OUT / "four-by-four.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"  value={data['value_for_black']} black_wins={data['black_wins']} "
              f"reachable={data['reachable_positions']}")

    if args.what in ("all", "depth"):
        print("search depth study…")
        data = depth_study()
        (OUT / "search-depth.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

    if args.what in ("all", "greedy"):
        print("greedy dominance check…")
        data = greedy_check()
        (OUT / "greedy-check.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

    print(f"written to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
