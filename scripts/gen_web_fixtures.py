"""Generate cross-language fixtures: Python referee vs the TypeScript mirror.

Writes ``frontend/src/fixtures.json`` containing

* ``positions``  — board states with the referee's legal moves and flip sets
* ``bot_moves``  — what each deterministic official bot plays in those states

``frontend/src/engine.test.ts`` replays them against the browser engine and the
ported bots, so "the web version matches the server version" is a checked claim
rather than a hope.

Usage:  python scripts/gen_web_fixtures.py
"""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.core import BLACK, WHITE, Position  # noqa: E402
from arena.botapi import BotState  # noqa: E402

DETERMINISTIC_BOTS = (
    "greedy-loser",
    "greedy-winner",
    "corner-poison",
    "mobility-controller",
    "positional",
)


def load_bot(bot_id: str):
    path = ROOT / "bots" / "official" / bot_id / "bot.py"
    spec = importlib.util.spec_from_file_location(f"fixture_{bot_id.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module.BotImpl()


def random_positions(count: int, seed: int = 424242) -> list[Position]:
    rng = random.Random(seed)
    out: list[Position] = [Position.start(8)]
    for _ in range(count):
        pos = Position.start(8)
        plies = rng.randint(0, 46)
        for _ in range(plies):
            legal = pos.legal_moves()
            if not legal:
                break
            pos, _ = pos.play(rng.choice(legal))
        if pos.legal_moves():
            out.append(pos)
    return out


def main() -> int:
    positions = random_positions(40)
    engine_fixtures = []
    for pos in positions:
        legal = pos.legal_moves()
        engine_fixtures.append({
            "key": pos.to_key(),
            "to_move": pos.to_move,
            "legal": legal,
            "flips": {str(mv): sorted(pos.flips(mv)) for mv in legal},
            "counts": list(pos.counts()),
            "terminal": pos.is_terminal(),
        })

    bots = {bid: load_bot(bid) for bid in DETERMINISTIC_BOTS}
    bot_moves = []
    for pos in positions:
        for bid, bot in bots.items():
            state = BotState(
                position=pos,
                you=pos.to_move,
                legal=tuple(pos.legal_moves()),
                move_ms=1000,
                total_ms=60000,
                remaining_ms=60000,
                objective={"objective": "anti", "visibility": "public", "target": None},
                move_no=pos.move_no,
                seed=7,
                rules={"id": "anti-8", "mode": "anti", "size": 8},
                game_id="fixture",
            )
            try:
                mv = bot.choose(state)
            except Exception as exc:  # noqa: BLE001
                print(f"  ! {bid} failed on {pos.to_key()[:24]}: {exc}")
                continue
            bot_moves.append({"bot": bid, "key": pos.to_key(), "you": pos.to_move, "move": int(mv)})

    payload = {
        "generated_by": "scripts/gen_web_fixtures.py",
        "engine_version": "1.0.0",
        "positions": engine_fixtures,
        "bot_moves": bot_moves,
    }
    target = ROOT / "frontend" / "src" / "fixtures.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {len(engine_fixtures)} positions and {len(bot_moves)} bot moves -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
