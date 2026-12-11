# Bot tutorial

> **中文摘要**：从零写一个能进排行榜的机器人。先用单步启发式跑通协议，再逐步加评估特征与搜索。文章给出可运行的 Python 代码、C++ 骨架、本地测试流程与投稿步骤。

This walks from an empty directory to a bot that plays respectably, using only
what ships in this repository. No GPU, no services.

## 0. Understand the inversion first

Before writing code, internalise what changes when the win condition flips:

| Classic Othello | Anti-Othello |
|---|---|
| Corners are the best squares | Corners are the **worst**: a corner is a disc you can never lose |
| Stable discs are an asset | Stable discs are **permanent liability** |
| More mobility is better | Mobility is an **obligation** — being forced to move costs you |
| Being flipped is bad | Being flipped is **good**: it removes your discs |
| Having few discs is bad | Having few discs is the **win condition** |

Everything below follows from that table. Do not port an Othello evaluation
function by negating one weight; the sign flips are not uniform.

## 1. Minimal bot (10 minutes)

```
my-bot/
  bot.json
  bot.py
```

`bot.json`:

```json
{
  "id": "my-bot",
  "name": "My Bot",
  "author": "your-handle",
  "version": "1.0.0",
  "language": "python",
  "entry": "bot.py",
  "class": "BotImpl",
  "protocol": 1,
  "official": false,
  "ranked": true,
  "training_allowed": true,
  "source_license": "MIT",
  "strategy": "one-ply-min-own-discs",
  "strategy_family": "heuristic",
  "sizes": [8],
  "modes": ["anti"],
  "summary": "One ply, fewest own discs.",
  "description": "A starting point.",
  "strengths": ["fast"],
  "weaknesses": ["no lookahead"]
}
```

`bot.py`:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # repo root

from arena.botapi import BotBase, BotState


class BotImpl(BotBase):
    def choose(self, state: BotState) -> int:
        best, best_key = state.legal[0], None
        for mv in state.legal:
            nxt, flipped = state.position.play(mv)
            own = nxt.cells.count(state.you)
            key = (own, -len(nxt.legal_moves()))
            if best_key is None or key < best_key:
                best, best_key = mv, key
        return best
```

Check it:

```bash
arena validate --bot ./my-bot
arena play --black random --white my-bot --allow-untrusted
```

`validate` checks the metadata, imports the file and runs a live protocol
handshake. If it passes, the bot is structurally correct.

## 2. Test it properly

One game tells you nothing. Use a small tournament with colour swapping:

```bash
arena register --bot ./my-bot
arena benchmark --bot my-bot --against random,greedy-loser,positional --openings 3 --time 120
```

`benchmark` plays a gauntlet and prints the per-opponent record. Compare against
the reference numbers in the README: if you cannot beat `random` at ≥ 0.75, your
evaluation is upside down somewhere.

## 3. Add a real evaluation

`engine/features.py` gives you fourteen features, all from one player's point of
view, higher-is-better:

| Feature | Meaning | Typical anti weight |
|---|---|---|
| `disc_diff` | (own − opp)/64 | **negative** |
| `mobility` | own legal moves/20 | small positive |
| `opp_mobility` | opponent legal moves/20 | **positive** |
| `potential_own` | own empty-neighbour cells/20 | small negative |
| `potential_opp` | opponent's/20 | positive |
| `corners_own` | own corners/4 | **negative** |
| `corners_opp` | opponent corners/4 | **positive** |
| `edges_own` | own non-corner edges/24 | negative |
| `edges_opp` | opponent's/24 | positive |
| `frontier_own` | own discs next to an empty cell/32 | **positive** (be capturable) |
| `frontier_opp` | opponent's/32 | small |
| `stability_own` | approximately stable own discs/32 | **negative** |
| `stability_opp` | opponent's/32 | positive |
| `parity` | +1 if the side to move takes the last cell | small |

```python
from engine.features import score_bb
from engine import bitboard as bb

WEIGHTS = {
    "disc_diff": -0.9, "mobility": 0.2, "opp_mobility": 0.55,
    "potential_own": -0.1, "potential_opp": 0.25,
    "corners_own": -1.3, "corners_opp": 0.95,
    "edges_own": -0.4, "edges_opp": 0.28,
    "frontier_own": 0.42, "frontier_opp": -0.16,
    "stability_own": -1.0, "stability_opp": 0.65,
    "parity": 0.18,
}

def choose(self, state):
    p, o = bb.from_position(state.position)
    if state.you != 1:
        p, o = o, p
    best, best_val = state.legal[0], None
    for mv in state.legal:
        np_, no_ = bb.apply_move(p, o, 1 << mv)
        val = score_bb(np_, no_, WEIGHTS)   # from *my* point of view
        if best_val is None or val > best_val:
            best, best_val = mv, val
    return best
```

Note the sign conventions: `score_bb(p, o, …)` is always "how good is this for
the player whose discs are in `p`".

## 4. Add search

One ply is myopic. A negamax with alpha-beta and a depth cap is ~40 lines:

```python
WIN = 1_000_000

def negamax(p, o, depth, alpha, beta):
    moves = bb.moves(p, o)
    if not moves:
        if not bb.moves(o, p):                      # terminal
            pn, on = p.bit_count(), o.bit_count()
            if pn < on: return WIN + (on - pn)      # fewer discs wins
            if pn > on: return -WIN - (pn - on)
            return 0
        return -negamax(o, p, depth, -beta, -alpha) # opponent passes
    if depth == 0:
        return score_bb(p, o, WEIGHTS) * 100
    best = -WIN * 2
    m = moves
    while m:
        low = m & -m
        m ^= low
        np_, no_ = bb.apply_move(p, o, low)
        val = -negamax(no_, np_, depth - 1, -beta, -alpha)
        if val > best: best = val
        if val > alpha: alpha = val
        if alpha >= beta: break
    return best
```

Two details that bite people:

- **A pass must not consume depth.** If the opponent is stuck, recurse with the
  same depth, otherwise you will search a "pass" as if it were a move.
- **Terminal value must be the game result, not the disc difference.** In
  Anti-Othello, `own − opp` is the wrong sign for utility; use
  `+WIN + (opp − own)` when you win.

Wrap it in iterative deepening with a wall-clock check so a timeout never
happens:

```python
deadline = time.perf_counter() + state.move_ms * 0.8 / 1000
for depth in range(1, 10):
    try:
        _, best = search_root(depth)
    except SearchTimeout:
        break
```

## 5. C++

The C++ path is the same protocol; `sdk/cpp/main.cpp` contains a dependency-free
JSON reader, a board and a complete bot.

```bash
cd sdk/cpp
g++ -O2 -std=c++11 -o bot main.cpp     # or: cl /EHsc /O2 main.cpp
```

Add to `bot.json`:

```json
{"language": "cpp", "entry": "bot", "run": ["bot"]}
```

Then:

```bash
arena validate --bot ./sdk/cpp
```

Compile time is measured separately from match time — build first, then run.

## 6. Common mistakes

| Symptom | Cause |
|---|---|
| Loses every game as black and white | Evaluation sign flipped: you are maximising your own discs |
| `illegal` violation on move 1 | You returned a `(row, col)` where an index was expected, or played a non-flipping cell |
| `protocol` violation | You printed something to stdout that was not JSON (a debug line, a banner) |
| `crash` after ~30 moves | Unbounded recursion or a dict that grows without limit in the search |
| `timeout` on long games only | You ignore `remaining_ms` and only respect `move_ms` |
| Beats `random`, loses to everything else | One-ply evaluation with no opponent model; add search or mobility |

## 7. Submitting

1. Run `python -m pytest` in the repository — your change must not break it.
2. `arena validate --bot ./my-bot` must pass.
3. Fork the repository, add `bots/community/<your-handle>/<bot-id>/v1/`, open a
   pull request.
4. A human reviews the code. Nothing runs automatically: CI never executes
   pull-request code, by design.
5. Once approved, an operator schedules matches and your bot appears on the
   ladder.

Your bot keeps its own licence; submitting grants the project permission to
execute, evaluate, archive and publish its match results.

## 8. Where to go next

- Read `bots/official/hybrid/bot.py` for a phase-aware search with an exact
  endgame.
- Read `bots/official/mcts/bot.py` for the misère backpropagation subtlety.
- Read `evolution/genome.py` to see what a learned evaluation looks like, then
  run `arena train` and compare your hand-tuned weights with the evolved ones.
