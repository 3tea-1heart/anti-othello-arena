# Rules

> **中文摘要**：标准反黑白棋规则。8×8 棋盘、四子开局、黑先；只能在能翻转对方棋子的位置落子；无合法行动自动跳过，双方皆无行动即终局；终局棋子**更少**者获胜。超时、崩溃、非法落子一律判负，与棋子数无关。不同棋盘尺寸与规则版本使用独立排行榜。

The authoritative implementation is `engine/core.py` (rules mechanics) and
`engine/rules.py` (objectives and outcomes). This document describes what that
code does. If they disagree, the code is wrong and the test suite should catch
it.

## 1. Board and pieces

- Square board, default size 8×8. Sizes 4, 6, 8, 10 and 12 are supported.
- Two sides: **black** and **white**. Black moves first.
- Cells are `empty`, `black`, `white` or `wall` (obstacles, custom mode only).
- Index convention: `idx = row * size + col`, `row = 0` at the top, `col = 0` at
  the left. The protocol uses 0-based `(row, col)` pairs.

## 2. Opening position

The classic four-disc opening, scaled for any even board size `n >= 4` with
`a = n/2 - 1`, `b = n/2`:

```
(a,a) = white    (a,b) = black
(b,a) = black    (b,b) = white
```

On 8×8 that is the familiar d4/e5 white, e4/d5 black. Black has four legal
opening moves: d3, c4, f5, e6.

## 3. A move

A move is legal when the cell is empty **and** placing your disc there flips at
least one opponent disc. Flipping works along the eight rays from the played
cell: walk outward while you see opponent discs; if the ray terminates in one of
your own discs, every opponent disc on that ray flips. A ray that hits an empty
cell, a wall, or the edge flips nothing.

All eight directions are resolved independently, so one move can flip in up to
eight directions at once.

## 4. Passing

If the side to move has no legal move, it passes automatically. The turn stays
with the same player. A pass is not a move: it does not increment the move
counter, and the player is not asked for input.

The engine implements this inside `Position.play()`: after a move, if the
opponent has no legal reply, `to_move` remains unchanged and `passes` increments.

## 5. End of the game

The game ends when:

- the board is full, **or**
- neither side has a legal move — even if empty squares remain.

This second case is common in Anti-Othello and must not be treated as "the board
is full". A game can end with a dozen empty cells.

## 6. Scoring

Let `b` and `w` be the final disc counts.

| Objective | Winner |
|---|---|
| `anti` (official) | fewer discs: `b < w` → black, `w < b` → white, equal → draw |
| `standard` | more discs: `b > w` → black, `w > b` → white, equal → draw |
| `exact` | smaller `|own − target|`; equal distances draw |
| `hidden` | each side scored against its own private goal, normalised to [0,1] |

**Empty squares are never counted as discs for either side.** There is no
"unplayed disc" bonus. A player who is wiped out entirely (zero discs) has the
best possible anti-Othello result.

## 7. Violations

A violation is an immediate loss for the offending side, **regardless of the
final disc count**:

| Violation | Meaning |
|---|---|
| `timeout` | exceeded the per-move budget or the total clock |
| `illegal` | returned a move that is not in the legal set |
| `crash` | the process died, or the in-process bot raised |
| `protocol` | malformed message, wrong type, oversized output |
| `forfeit` | explicit resignation |

This is the rule that makes the ladder meaningful. In a game where losing means
winning, "deliberately fail" would otherwise be a strategy. It is not: a
violation scores zero points, always, and cannot be converted into a win.

The referee also refuses to accept a bot's own report of the board, the clock,
the score or the result. Everything is recomputed from the move list.

## 8. Modes and ladders

Each ruleset has its own ladder. Results are never mixed across board sizes,
rule versions or time budgets.

| id | Mode | Notes |
|---|---|---|
| `anti-4` | anti | Exhaustively solvable; black has a forced win (see research notes). |
| `anti-6` | anti | Black also favoured; endgame solving is feasible late. |
| `anti-8` | anti | The official ranked ladder. |
| `anti-10` | anti | Large board, separate ladder. |
| `anti-12` | anti | Large board, separate ladder. |
| `standard-8` | standard | Control experiment: most discs wins. |
| `anti-switch-8` | switch | Standard until ply 30, anti after ply 44. |
| `anti-exact-8` | exact | Both sides aim for exactly 16 discs. Unranked. |
| `anti-hidden-8` | hidden | Private objectives; not zero-sum. Unranked. |

### Objective switching

`anti-switch-8` is public and fixed: the objective is `standard` from ply 0,
`standard` is still in force at ply 30, and from ply 44 onward the objective is
`anti`. The winner is decided by the objective in force at the end. The referee
cannot change the switch points during a game; they are part of the ruleset
version and are shown to both bots.

### Hidden objectives

`anti-hidden-8` gives each side a private goal. A bot is told only its own goal.
Because the game is no longer zero-sum, this mode is never ranked.

### Exact target

`anti-exact-8` gives each side a target disc count. The winner is whoever ends
closer to their own target; equal distances draw. Both sides are told their own
target; the mode is unranked because "closest to a target" is not a win/loss
objective and does not compose into a sensible Elo ladder.

## 9. Custom rulesets

`RuleSet` supports:

- `size` — any even size ≥ 4
- `initial_key` — an explicit position (see the serialisation format below)
- `obstacles` — cell indices that become walls
- `switches` — a list of `(ply, objective)` transitions
- `targets`, `hidden_goals`
- `time_per_move_ms`, `time_total_ms`

A custom ruleset gets its own `id`, and therefore its own ladder. Adding one does
not require touching the engine.

## 10. Position serialisation

Positions serialise to a compact string:

```
size/to_move/passes/move_no/cells
```

- `to_move`: `1` = black, `2` = white
- `cells`: one character per cell, row-major — `.` empty, `x` black, `o` white, `#` wall

Example, the 8×8 opening:

```
8/1/0/0/...........ox....xo.......................................
```

The format is used for opening definitions, game records and replay
verification. `Position.to_key()` / `Position.from_key()` are exact inverses, and
the test suite checks the round-trip.

## 11. Reproducibility

A game is fully determined by:

```
(ruleset, initial position, black bot + version, white bot + version, seed, time budget)
```

Given those, the referee is deterministic. Randomness inside a bot is that bot's
responsibility; the referee passes a `seed` in every state message and expects
deterministic bots to use it. This is why a deterministic bot is never re-run
hundreds of times on the same opening: those would be duplicates, not samples.
