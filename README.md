# Anti-Othello Arena

An open algorithmic arena for **anti-reversi** — Othello where the side with
**fewer** discs at the end wins.

- **Play in the browser** → <https://3tea-1heart.github.io/anti-othello-arena/>
- **[Nine endgame puzzles](https://3tea-1heart.github.io/anti-othello-arena/#/studies/1)** · Choose a move in an archived game. Compare every legal alternative, step through optimal play and jump back to the source position.
- **[九道实战残局](https://3tea-1heart.github.io/anti-othello-arena/#/studies/1)** · 点棋盘或坐标作答，换一条路线看最优应对。分差始终从出题一方计算。遇到对方无棋可走时，留意谁能连续落子。
- **Source** → <https://github.com/3tea-1heart/anti-othello-arena>
- **Research notes** → [`docs/RESEARCH.md`](docs/RESEARCH.md)

[中文说明](#中文说明) · [Rules](docs/RULES.md) · [Bot protocol](docs/BOT_PROTOCOL.md) · [Tutorial](docs/BOT_TUTORIAL.md) · [Architecture](docs/ARCHITECTURE.md) · [Training](docs/TRAINING.md) · [Deployment](docs/DEPLOYMENT.md) · [Security](docs/SECURITY.md)

---

The puzzles come from completed 8×8 games with two to six empty squares. The browser explores every continuation using the existing automatic-pass referee and optimizes the final disc margin. The archive stores what the bots actually played. A puzzle may have a better move. Python verifies each position and margin independently in `tests/test_endgame_studies.py`. After building the frontend with `VITE_BASE=/anti-othello-arena/`, run `node --test scripts/studies-smoke.mjs` from `frontend` with Chrome installed.

## What this is

Othello strategy is built on accumulation: corners are stable, edges are solid,
more discs is better. Invert the win condition and the same mechanics produce
opposite conclusions — a corner becomes an unrecoverable liability, a stable
disc becomes a point you can never shed, and mobility stops being a resource and
becomes an obligation.

This project is not practice at losing. It is the study of **forced
interaction**: when an opponent does not want to win, how do you constrain the
game so that they must?

Concretely, the repository ships:

| Component | What it does |
|---|---|
| `engine/` | Trusted referee. A readable reference engine for any board size, plus a 8×8 bitboard engine, cross-validated against each other on random positions and complete games. |
| `arena/` | Protocol, sandboxed execution, match runner, tournament manager, Elo + Glicko-2, SQLite persistence, static export, CLI. |
| `bots/official/` | Eleven real bots with genuinely different mechanisms (see below). |
| `evolution/` | Genetic training of an interpretable evaluation function, with checkpoint/resume and a validation-gated promotion rule. |
| `sdk/python`, `sdk/cpp` | Bot SDKs. Both are exercised by the test suite; the C++ one builds with `g++ -std=c++11` and no dependencies. |
| `frontend/` | React + Vite static site. Real engine and real bots running in the page. |
| `backend/` | Optional FastAPI service for uploads, queues, admin operations. Local only. |

## The rules, in five lines

1. 8×8 board, four-disc opening, black moves first.
2. You may only play where you flip at least one opponent disc, in all eight directions.
3. No legal move means you pass; when neither side can move the game ends, even with empty squares left.
4. Fewest discs at the end wins; equal counts draw.
5. Timeout, crash, illegal move or protocol error is an **immediate loss**, regardless of the disc count.

Rule 5 is what makes the ladder meaningful: you cannot farm rating by failing on
purpose, because failing is the one thing that always loses.

## Official bots

Each one is a different mechanism, not the same search with a different depth.

| Bot | Mechanism |
|---|---|
| **V0 Random** | Uniform random, seeded and reproducible. The floor. |
| **V1 Greedy Loser** | One ply, minimise own disc count. The naive misère heuristic. |
| **V2 Greedy Winner** | One ply, maximise own disc count. The wrong-objective control. |
| **V3 Corner Poison** | Bait the opponent into corners, which are permanent debts; avoid owning stable discs. |
| **V4 Mobility Controller** | Control who is *forced* to move. Penalises letting the opponent run out of moves. |
| **V5 Positional** | Fourteen features, three phase weight sets, two plies. |
| **V6 Minimax** | Negamax, alpha-beta, iterative deepening, transposition table, move ordering. |
| **V7 MCTS** | UCT, with rewards attached to the player who moved into a node — the subtle part in a misère game. |
| **V8 Endgame Solver** | Exact negamax inside the solved horizon; deliberate delay outside it. |
| **V9 Hybrid** | Phase-dependent evaluation, aspiration windows, exact endgame, history heuristic. |
| **VX Evolution** | Weights and search budget evolved by the Evolution Lab. |

## What the current data says

440 games on the 8×8 anti-objective ladder, both colours for every opening:

| # | Bot | Elo | Score rate | Avg own discs | ms/move |
|---|---|---|---|---|---|
| 1 | VX Evolution | 1915 | 0.969 | 18.3 | 45 |
| 2 | V6 Minimax | 1802 | 0.856 | 21.2 | 124 |
| 3 | V5 Positional | 1665 | 0.662 | 28.9 | 6 |
| 4 | V9 Hybrid | 1654 | 0.669 | 26.6 | 112 |
| 5 | V4 Mobility | 1547 | 0.519 | 31.6 | 0.3 |
| 6 | V3 Corner Poison | 1438 | 0.512 | 32.8 | 0.3 |
| 7 | V1 Greedy Loser | 1398 | 0.350 | 34.9 | 0.2 |
| 8 | V7 MCTS | 1370 | 0.275 | 38.0 | 102 |
| 9 | V8 Endgame Solver | 1363 | 0.263 | 36.8 | 12 |
| 10 | V0 Random | 1358 | 0.269 | 38.8 | 0.0 |
| 11 | V2 Greedy Winner | 1294 | 0.156 | 41.5 | 0.1 |

Three things worth noticing:

- **Naive greed is not dominant.** "Just take fewer discs" scores 0.350, and only
  0.500 against Random. Misère greed is a starting point, not a strategy.
- **The evolved bot beats the best hand-written search** (6–1–1 head to head)
  while spending a third of the time per move.
- **Black does not have the advantage on 8×8** (45.7% black wins) — the opposite
  of classic Othello. On 4×4 black *does* have a forced win (64.3%, and we
  verified it by exhaustive search).

The full analysis, with caveats about sample sizes, is in
[`docs/RESEARCH.md`](docs/RESEARCH.md).

## Quick start

```bash
git clone https://github.com/3tea-1heart/anti-othello-arena
cd anti-othello-arena
python -m pip install -e ".[dev]"

python -m arena.cli selftest          # engine, referee, rating, in one shot
python -m pytest                       # 167 tests
python -m arena.cli list-bots
python -m arena.cli play --black random --white positional --verbose
```

Play a small tournament and build the site:

```bash
python -m arena.cli tournament --bots all --rules anti-8 --openings 2 --time 150 --workers 4
python -m arena.cli export
cd frontend && npm install && npm run dev
```

Train the evolution bot (laptop CPU, no GPU):

```bash
python -m arena.cli train --generations 12 --population 12 --games 2 --workers 4
python -m arena.cli evaluate --bot data/runs/evolution/candidates/G0012/genome.json
python -m arena.cli promote  --bot data/runs/evolution/candidates/G0012/genome.json
```

## Write a bot

A bot is a directory with `bot.json` plus an entry file. The protocol is JSON
Lines over stdin/stdout; one long-running process per game.

```python
# my-bot/bot.py
from arena.botapi import BotBase, BotState

class BotImpl(BotBase):
    def choose(self, state: BotState) -> int:
        # state.legal holds flat board indices and is never empty.
        return state.legal[0]
```

```bash
arena validate --bot ./my-bot          # metadata + live protocol handshake
arena register --bot ./my-bot          # copies into bots/community/
```

Full details: [`docs/BOT_PROTOCOL.md`](docs/BOT_PROTOCOL.md) and
[`docs/BOT_TUTORIAL.md`](docs/BOT_TUTORIAL.md). Formal submissions go through a
GitHub pull request — the static site cannot accept uploads and does not pretend
to.

## Deploy

Two compatible modes, described in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md):

- **A — GitHub-first, near-zero cost (shipped).** Repository + Pages + pull
  requests + a small CI. The site is fully static; browser bots run in the page.
- **B — standalone backend (runnable locally, not deployed).** FastAPI, upload
  queue, sandboxed evaluation, admin console. `docker compose up` or
  `arena serve`.

Nothing in this repository provisions a paid resource.

## Honest limitations

- GitHub Pages cannot execute Python or C++ bots. Browser play uses in-page
  implementations; five of them are verified move-for-move against Python by
  `frontend/src/engine.test.ts`.
- The browser bots are exact for 8×8 only; other sizes fall back to a simplified
  heuristic and are weaker.
- Pure-Python search limits 8×8 depth. That is part of why Minimax beats MCTS
  under a short clock.
- The local sandbox (Windows Job Object / POSIX rlimit) is **not** a security
  boundary against a determined attacker. Community code is never executed
  automatically; see [`SECURITY.md`](SECURITY.md).
- Live online human-vs-human play, an automatic submission queue and public
  sandboxed evaluation need the backend, which is implemented but not deployed.
- Sample sizes are small. Every claim in the research notes carries its `n`.

## Repository layout

```
engine/      reference + bitboard + rules + features
arena/       protocol, sandbox, runner, tournament, rating, db, export, cli
bots/        official/ and community/  (bot.json + entry)
evolution/   genome, trainer, evaluation
frontend/    React + Vite static site (data/ is generated)
backend/     optional FastAPI service
sdk/         python + cpp bot SDKs
scripts/     fixture generation, maintenance
tests/       engine, protocol, referee, sandbox, tournament, rating, evolution
docs/        rules, protocol, tutorial, architecture, training, deployment, security, research
data/        local SQLite, runs, backups (git-ignored)
```

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). The short version: run the tests, keep
the engine and the browser mirror in sync (regenerate fixtures with
`python scripts/gen_web_fixtures.py`), and never let CI execute pull-request
code.

## Licence

Platform code MIT. Community bots remain their authors'. Published game records,
ratings and derived statistics are CC BY 4.0. See [`LICENSE`](LICENSE).

---

## 中文说明

**反黑白棋（Anti-Othello / Anti-Reversi）**：终局时棋子**更少**的一方获胜。

- **在线试玩** → <https://3tea-1heart.github.io/anti-othello-arena/>
- **源码** → <https://github.com/3tea-1heart/anti-othello-arena>

### 这是什么

普通黑白棋是"抢地盘"：角落稳定、边缘稳固、棋子越多越好。把胜负判据翻过来，同一套机制给出相反结论——角落变成无法挽回的负债，稳定子变成永远甩不掉的分，行动力从资源变成义务。

这个项目研究的不是"怎样输棋"，而是**强制交互**：当一个对手并不想赢时，你如何通过约束让ta不得不赢。

### 规则（五条）

1. 8×8 棋盘，四子开局，黑先。
2. 只能在能翻转对方棋子的位置落子，八个方向全部翻转。
3. 无合法行动自动跳过；双方皆无行动即终局，即使还有空格。
4. 终局棋子更少者获胜，相等为平局。
5. 超时、崩溃、非法落子、协议错误一律判负，与棋子数无关。

第 5 条让排行榜有意义：你无法通过"故意失败"刷分，因为失败本身就是唯一的输法。

### 当前数据（8×8 反目标天梯，440 局，每个开局双方各执一次）

| 名次 | 机器人 | Elo | 得分率 | 平均己方棋子 | 每手耗时 |
|---|---|---|---|---|---|
| 1 | VX Evolution | 1915 | 0.969 | 18.3 | 45 ms |
| 2 | V6 Minimax | 1802 | 0.856 | 21.2 | 124 ms |
| 3 | V5 Positional | 1665 | 0.662 | 28.9 | 6 ms |
| 4 | V9 Hybrid | 1654 | 0.669 | 26.6 | 112 ms |
| 5 | V4 Mobility | 1547 | 0.519 | 31.6 | 0.3 ms |
| 6 | V3 Corner Poison | 1438 | 0.512 | 32.8 | 0.3 ms |
| 7 | V1 Greedy Loser | 1398 | 0.350 | 34.9 | 0.2 ms |
| 8 | V7 MCTS | 1370 | 0.275 | 38.0 | 102 ms |
| 9 | V8 Endgame Solver | 1363 | 0.263 | 36.8 | 12 ms |
| 10 | V0 Random | 1358 | 0.269 | 38.8 | 0.0 ms |
| 11 | V2 Greedy Winner | 1294 | 0.156 | 41.5 | 0.1 ms |

三个值得注意的结论：

- **朴素贪心求败并不支配**：得分率 0.350，对随机机器人也只有 0.500。"尽量少吃子"是起点，不是策略。
- **进化机器人击败了最好的手写搜索**（相互战绩 6–1–1），而且每手耗时只有三分之一。
- **8×8 上黑方并不占优**（黑胜 45.7%），与普通黑白棋相反。4×4 上黑方确有必胜解（黑胜 64.3%，已用穷举验证）。

完整分析（含样本量说明）见 [`docs/RESEARCH.md`](docs/RESEARCH.md)。

### 快速开始

```bash
git clone https://github.com/3tea-1heart/anti-othello-arena
cd anti-othello-arena
python -m pip install -e ".[dev]"
python -m arena.cli selftest
python -m pytest
python -m arena.cli tournament --bots all --rules anti-8 --openings 2 --time 150 --workers 4
python -m arena.cli export
cd frontend && npm install && npm run dev
```

训练进化机器人（普通 CPU，不需要 GPU）：

```bash
python -m arena.cli train --generations 12 --population 12 --games 2 --workers 4
python -m arena.cli evaluate --bot data/runs/evolution/candidates/G0012/genome.json
python -m arena.cli promote  --bot data/runs/evolution/candidates/G0012/genome.json
```

### 投稿

机器人是一个目录：`bot.json` 加入口文件，通过 JSON Lines 标准输入输出通信。

```bash
arena validate --bot ./my-bot     # 检查元数据并做一次真实协议握手
arena register --bot ./my-bot     # 复制到 bots/community/
```

正式投稿通过 GitHub Pull Request。静态站点无法接收上传，也不会假装接收。

### 已知局限

- GitHub Pages 是静态托管，无法在服务器上运行 Python/C++ 机器人；网页对战使用浏览器内实现，其中五个已通过测试逐手验证与 Python 一致。
- 浏览器机器人在 8×8 上是精确移植；其他尺寸退化为简化启发式。
- 纯 Python 搜索限制了 8×8 深度，这是 Minimax 在短时限下强于 MCTS 的原因之一。
- 本地沙箱（Windows Job Object / POSIX rlimit）**不是**对抗坚定攻击者的安全边界。社区代码默认不会自动执行。
- 真实在线对战、自动投稿队列与公共沙箱评测需要独立后端；本地版本已实现，未公开部署。
- 样本量有限，研究笔记中的每个结论都标注了 n。

### 许可

平台代码 MIT。社区机器人版权归作者。公开对局记录、评分与派生统计以 CC BY 4.0 发布。
