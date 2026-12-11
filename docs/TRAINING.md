# Training the Evolution bot

> **中文摘要**：基因是 14 个评估权重加 3 个搜索参数。适应度在训练池上计算，但晋升必须在留出对手与留出开局上验证。训练可在普通 CPU 上运行，支持断点续训与预算上限。

## Why not a neural network

The first version deliberately avoids one. A fourteen-number weight vector is:

- trainable on a laptop CPU in minutes, with no GPU and no paid API
- readable — you can look at the champion and say what it believes
- comparable to the hand-written bots, because it uses the same feature set
- evolvable with a simple genetic algorithm, which is easy to verify and to
  reason about

If a learned model is ever added, it should sit beside this one, not replace the
interpretable baseline.

## The genome

```json
{
  "weights": {
    "disc_diff": -2.379, "mobility": 0.143, "opp_mobility": -0.679,
    "potential_own": -0.272, "potential_opp": 0.202,
    "corners_own": -1.486, "corners_opp": 1.100,
    "edges_own": -0.673, "edges_opp": 0.598,
    "frontier_own": 0.335, "frontier_opp": 0.626,
    "stability_own": -1.358, "stability_opp": 1.010,
    "parity": 0.013
  },
  "search": {"depth": 3, "endgame_empties": 5, "time_fraction": 0.654}
}
```

Weights are bounded symmetrically around zero. The sign is part of what evolution
discovers: the trainer is not told that corners are bad, only that a corner
weight can range over `[-3, 3]`.

Search parameters are bounded too: depth 1–4, endgame horizon 3–12, time
fraction 0.40–0.95. Nothing can evolve into "search forever".

## The loop

```
population (16)
  │
  ├─ evaluate every genome on the training pool
  │    6 heuristic opponents × 3 games, colours swapped, 4 fixed openings
  │
  ├─ fitness = score rate + 0.12 × normalised disc margin − 0.5 × violation rate
  │
  ├─ keep the top 2 unchanged (elitism)
  ├─ breed the rest: tournament selection (k=3) → crossover or clone → mutate
  ├─ reject offspring closer than 0.02 L1 to an existing member (diversity guard)
  │
  ├─ every 3rd generation: evaluate the champion on the held-out pool
  │
  └─ checkpoint state.json, append to history, update hall of fame
```

### Three pools, strictly separated

| Pool | Opponents | Openings | Used for |
|---|---|---|---|
| train | random, greedy-loser, greedy-winner, corner-poison, mobility, positional | seeds 1000+ | selection |
| validation | minimax, hybrid | seeds 5000+ | promotion |
| test | endgame-solver | seeds 9000+ | reporting only |

The test pool is never used to make a decision. That is the whole point: without
it, "training improved" only means "it memorised the opponents".

### Hall of fame

The best genomes ever seen are archived and occasionally re-enter the training
pool as sparring partners. Without this, a population can over-fit the current
strongest bot and lose the ability to beat older strategies.

## Commands

```bash
# a quick run you can do while reading this
python -m arena.cli train --generations 6 --population 8 --games 2 --workers 4 --time 40

# a real run (what produced the current champion)
python -m arena.cli train --generations 24 --population 16 --games 3 \
    --workers 10 --time 50 --seed 2026 --budget 1500

# resume from the last checkpoint
python -m arena.cli train --generations 40 --population 16 --games 3 --workers 10 --resume

# three-pool report
python -m arena.cli evaluate --bot data/runs/evolution/candidates/G0024/genome.json --games 48

# promote only if it beats the incumbent on held-out data
python -m arena.cli promote --bot data/runs/evolution/candidates/G0024/genome.json
```

Everything is deterministic given `--seed`: same seed, same population, same
result. The checkpoint is written after every generation, so a kill -9 loses at
most one generation.

## Promotion

`arena promote` does **not** look at training fitness. It:

1. loads the candidate and the incumbent;
2. evaluates both on the validation pool with the same openings and clock;
3. requires `candidate ≥ min_score` **and** `candidate ≥ incumbent + margin`;
4. reports the test-pool score, which played no part in the decision;
5. archives the old genome before overwriting anything;
6. appends the full decision — including refusals — to `data/runs/champions.json`.

A regression keeps the incumbent. That is why the champion's generation number
(17) is lower than the final generation trained (24): the later generations did
not clear the bar.

## What actually happened

24 generations, population 16, 336 games per generation, ~17 minutes on 10
worker processes on one laptop CPU.

| Generation | Best fitness | Mean fitness | Held-out validation |
|---|---|---|---|
| 0 | 0.978 | 0.480 | 0.667 |
| 4 | 0.997 | 0.786 | — |
| 9 | 0.999 | 0.798 | 0.667 |
| 12 | 1.054 | 0.896 | 0.833 |
| 15 | 1.021 | 0.936 | 1.000 |
| 16 | 1.056 | 0.932 | — |
| 23 | — | — | — |

Fitness above 1.0 is possible because the disc-margin bonus is added to a score
rate that can reach 1.0.

The promoted genome (generation 17) then scored **0.969 over 80 ladder games**,
finishing first and beating the best hand-written search 6–1–1. Average own disc
count 18.3 — the lowest of any bot, which is exactly the objective.

The learned weights are legible: `corners_opp +1.10`, `stability_opp +1.01`,
`corners_own −1.49`, `stability_own −1.36`, `disc_diff −2.38`. The bot wants the
opponent to own permanent discs and wants to own none. That is the anti-Othello
thesis, discovered rather than hand-coded.

## Cost

- CPU only. No GPU, no external API.
- ~17 minutes for 24 generations × 16 genomes × 21 games.
- Peak memory is a few hundred MB across workers.
- `--budget 1500` caps wall time; the loop stops cleanly between generations.

## Extending it

Ideas that fit the existing structure:

- **More features.** Add to `FEATURE_NAMES` and `WEIGHT_BOUNDS`; the genome, the
  trainer and the browser bot all read from those.
- **Coevolution.** Use the hall of fame as the opponent pool instead of fixed
  bots. Careful: it makes fitness non-stationary, so keep the validation pool
  fixed.
- **Per-phase weights.** Instead of one vector, evolve three (opening/midgame/
  endgame) and compare against V9's hand-tuned table.
- **Search-parameter evolution.** Depth and endgame horizon already evolve; a
  move-ordering temperature would be the next knob.
- **CMA-ES.** Swap the genetic operators for a covariance-matrix strategy on the
  same genome; the evaluation harness does not change.

Whatever you add, keep the three-pool separation. A model that only beats its
training opponents has not learned the game.
