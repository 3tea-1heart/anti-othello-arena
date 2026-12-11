# Architecture

> **中文摘要**：引擎、裁判、赛制、前端、后端五层解耦。引擎有参考实现与位棋盘两套，互相交叉验证；裁判独立于任何界面；前端是纯静态站点；后端可选。

## Principles

1. **The referee is independent of every UI.** `engine/` has no import from
   `frontend/`, `backend/` or `arena/`. You can run a game with nothing but
   Python.
2. **Two engines, cross-validated.** A readable reference implementation and a
   fast 8×8 bitboard implementation must agree on legal moves, flip sets,
   successor positions and terminal detection. `tests/test_bitboard_equivalence.py`
   checks this on random positions and complete games.
3. **Nothing a bot says is trusted.** The referee owns the position, recomputes
   legality, measures the clock and derives the result.
4. **Data is derived, never authoritative.** Ratings, leaderboards and analytics
   are recomputed from the raw game table. Nothing is stored as a final value
   that cannot be rebuilt.
5. **Adding a bot touches no core code.** Drop a directory with `bot.json` into
   `bots/`, and the registry finds it.

## Layers

```
┌──────────────────────────────────────────────────────────────┐
│ frontend/   React + Vite, static, reads data/*.json          │
│             owns a TypeScript mirror of the engine + bots    │
└───────────────────────────┬──────────────────────────────────┘
                            │ static JSON (arena export)
┌───────────────────────────┴──────────────────────────────────┐
│ arena/      protocol · sandbox · runner · tournament ·       │
│             rating · db · export · cli                       │
└───────────────────────────┬──────────────────────────────────┘
                            │
┌───────────────────────────┴──────────────────────────────────┐
│ engine/     core (reference) · bitboard (8x8) · rules ·      │
│             features · openings                              │
└──────────────────────────────────────────────────────────────┘

backend/  FastAPI, optional: uploads, job queue, admin API
evolution/ genome · trainer · evaluation   (uses arena + engine)
sdk/      python · cpp                     (external bot protocol)
```

## The engine

### `engine/core.py` — reference

`Position` is an immutable dataclass over a `bytearray` of length `size²`.
Straightforward loops over the eight directions; no clever bit tricks. It is the
implementation you read when you want to know what the rules *are*.

Cost: O(n²) per legal-move generation. Fine for a 60-move game, too slow for deep
search on 8×8.

### `engine/bitboard.py` — fast path

Two 64-bit integers hold black and white. `moves()` uses the classic shift-and-
mask technique; `flips()` walks each ray with a bounded loop. Only 8×8, by
design.

`tests/test_bitboard_equivalence.py` compares both engines on:

- legal move sets at random plies
- flip sets for every legal move
- successor position keys
- terminal detection and disc counts
- complete random games, move by move

If the two ever disagree, the test names the ply.

### `engine/rules.py` — objectives and outcomes

`RuleSet` is frozen and versioned. `decide()` is the single authority on who won:

```python
outcome = decide(final_position, rules, violation="timeout", offender=BLACK)
```

A violation always produces a loss for the offender, checked before the disc
count is even considered. That ordering is the anti-exploit guarantee, and
`tests/test_referee.py` pins it.

`objective_at(ply)` resolves switch-mode schedules; `objective_payload()` decides
what a bot is allowed to see (in `hidden` mode, only its own goal).

### `engine/features.py` — shared evaluation

Fourteen features from one player's point of view, plus a bitboard fast path that
can skip the O(64·8) stability approximation inside search leaves. The same
feature set is used by the hand-written bots and by the evolved genome, which is
what makes "did training help?" a fair comparison.

## The referee

`arena/runner.py` runs one game.

```
for each ply:
    ask the side to move for a move, with a deadline
    measure the wall time
    validate the move against the referee's own legal set
    apply it; the pass rule is handled by the engine
```

Three things it refuses to do:

- trust a reported board, clock or result
- accept a move it did not generate
- let a violation become anything other than a loss

`Player` is the seam: `InProcessPlayer` wraps a trusted Python object,
`SubprocessPlayer` speaks JSON Lines to a sandboxed process. The game loop does
not know which it is talking to.

## Isolation

`arena/sandbox.py` provides:

| Backend | Mechanism |
|---|---|
| `local` | separate process, minimal env, private temp cwd, wall-clock deadline, stdout line cap, stderr tail cap. Windows: Job Object with memory/process/CPU limits and kill-on-close. POSIX: `setrlimit` + new session. |
| `docker` | `--network none --read-only --pids-limit --memory --cap-drop ALL --user 65534` |

Neither is claimed to be a security boundary against a determined attacker. The
policy that follows from that: **community bots are never executed
automatically.** `player_from_spec()` raises unless the caller passes
`allow_untrusted` or uses the Docker backend. See [`SECURITY.md`](SECURITY.md).

## Tournaments

`arena/tournament.py`:

- **Colour-balanced scheduling.** Every opening is played twice per pairing, once
  with each colour. First-move advantage is real (see the research notes), so an
  unbalanced schedule would bias Elo.
- **Content-addressed jobs.** `game_id = sha1(rules | black | white | opening | seed | phase)`.
  Re-running a tournament skips games that already exist; a resume is exact and a
  duplicate is impossible.
- **Workers never write.** They return finished records; the parent is the only
  database writer.
- **Failures are classified.** A crashed worker is retried; a bot violation is a
  real (lost) game; an infrastructure error is reported as such.

Formats: `round-robin`, `double-round-robin`, `swiss`, `gauntlet`, `pairs`.

## Ratings

`arena/rating.py` computes Elo and Glicko-2 from the game list, plus aggregates
(wins/draws/losses, disc averages, move times, per-opponent records, recent form).

- Elo: start 1500, K = 40 / 28 / 20 by experience.
- Glicko-2: rating periods, so RD shrinks realistically rather than collapsing
  after one game.
- Draws score 0.5. Violations score 0 for the offender, always.

`leaderboard()` is a pure function of the games. There is no stored rating that
could drift from the record.

## Database

`arena/db.py` — SQLite, WAL, single writer.

Tables: `players`, `bots`, `bot_versions`, `submissions`, `rulesets`, `openings`,
`games`, `moves`, `tournaments`, `ratings`, `rating_history`, `training_runs`,
`generations`, `genomes`, `benchmarks`, `replay_files`, `system_events`.

`integrity_check()` verifies SQLite integrity, foreign keys, that a normally
terminated game has moves, and that winners are in `{0,1,2}`. `backup()` uses
SQLite's online backup API.

Why single writer: SQLite tolerates many readers and one writer. Rather than let
parallel workers fight over the lock, workers return records and the parent
writes. `Database.write()` takes `BEGIN IMMEDIATE`, so a stray second writer
fails fast instead of corrupting anything.

## Export

`arena/export.py` turns the database into static JSON for the site:

```
meta.json  bots.json  leaderboard.json  games.json  analytics.json
evolution.json  replays/<id>.json
```

Everything on the page is computed here, at build time. The site never fetches
from a server. Replays are capped and paginated; the current export is ~1.2 MB
for 1118 games.

## Frontend

React + Vite + TypeScript, `HashRouter` (so deep links work on Pages without
server rewrites), no chart library — the charts are hand-rolled SVG so the
aesthetic and the theme variables stay under control.

`src/lib/engine.ts` mirrors `engine/core.py`; `src/lib/bits.ts` mirrors
`engine/bitboard.py`. `scripts/gen_web_fixtures.py` exports 41 positions and 205
bot decisions from Python, and `src/engine.test.ts` replays them in TypeScript.
That is how "the web version matches the server version" is a checked claim
rather than a hope.

Bots that are time-limited on the server (Minimax) use a fixed depth in the
browser and are labelled "web edition". The random bot uses xorshift rather than
Python's Mersenne Twister and is also labelled.

## Backend

`backend/app/main.py` — FastAPI with:

- PBKDF2 passwords, HS256 JWTs
- upload with filename sanitisation, suffix allow-list and a size cap
- a SQLite-backed job queue with one worker thread
- tournament / training / evaluation jobs
- admin endpoints gated on `is_admin`

It is explicitly a **local** server. It refuses to schedule community bots unless
`AOA_ALLOW_UNTRUSTED=1`, and it says so in `/health`.

## Testing

| Suite | What it pins |
|---|---|
| `tests/test_engine.py` | rules, all eight flip directions, passes, terminal states, all modes |
| `tests/test_bitboard_equivalence.py` | reference vs bitboard, positions and full games |
| `tests/test_protocol.py` | encoding, tolerant parsing, hard limits |
| `tests/test_referee.py` | illegal / crash / timeout / pass, and that a violation always loses |
| `tests/test_sandbox.py` | deadlines, output caps, stderr caps, kill, env isolation |
| `tests/test_tournament.py` | determinism, colour balance, resume, dedupe, integrity |
| `tests/test_rating.py` | Elo, Glicko-2, aggregates, violations never win |
| `tests/test_evolution.py` | genome algebra, checkpoint/resume, budget, promotion refusal |
| `tests/test_backend.py` | auth, upload validation, traversal rejection, review flow |
| `frontend/src/engine.test.ts` | TS engine + ported bots vs Python fixtures |
