# Research notes: does Anti-Othello have strategic depth?

> **中文摘要**：本文用平台上的真实对局与穷举实验回答几个问题。结论按证据强度分级：**定理/穷举**、**统计观察**、**猜想**。核心发现：4×4 上黑方有必胜解；8×8 上黑方并不占优（黑胜 45.7%）；朴素贪心求败并不支配（对随机机器人仅 0.417–0.500）；先取角者 82.2% 最终失败；进化机器人击败最好的手写搜索。

Every number below comes from a run recorded in this repository. Raw data:
`data/public/games.jsonl` (1118 games), `data/benchmarks/*.json`,
`data/runs/evolution/`. The referee that produced them is
`engine/` and the test suite that pins it is `tests/`.

Evidence is labelled throughout:

- **[exhaustive]** — proven by complete enumeration, reproducible in seconds
- **[measured]** — a statistic over a stated sample; sample size given
- **[conjecture]** — a hypothesis the data is consistent with but does not prove

---

## 1. Does the first player have the advantage?

**On 4×4, black has a forced win. [exhaustive]**

An exhaustive, memoized minimax search of the initial 4×4 position returns
`value = +1000003` for Black: under optimal play, Black finishes with three
fewer discs. One optimal line ends at Black 6, White 9 with an empty square.
The search makes **80,345 calls** (including cache hits) and evaluates
**53,801 distinct (board, side to move) pairs**. The **57,336 serialized
positions** below also distinguish pass history.
Unlike the previous verifier, the search does not store cutoff bounds as
exact values. The opening result is unchanged; a regression test covers
`a2 a3 d4 a1 b4`, where White can force a six-disc win with `c4`.

```
python scripts/research_experiments.py --what 4x4
```

Reachable positions by ply:

| ply | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| positions | 1 | 4 | 12 | 42 | 120 | 392 | 1,096 | 2,686 | 6,250 | 11,208 | 15,638 | 13,878 | 6,009 |

These are counts of distinct reachable serialized positions, not frequencies
over played games. The distribution cannot tell us how often games end early.

**On 8×8, black does *not* have the advantage. [measured, n = 440]**

| Ruleset | Games | Black wins | Draws |
|---|---|---|---|
| anti-4 | 210 | **64.3%** | 7.1% |
| anti-6 | 210 | **62.4%** | 4.3% |
| anti-8 | 440 | **45.7%** | 2.7% |
| anti-10 | 120 | 48.3% | 0.8% |
| anti-12 | 90 | 53.3% | 1.1% |
| standard-8 (control) | 48 | 50.0% | 2.1% |

The 4×4 and 6×6 numbers are consistent with a genuine first-player advantage and
4×4 is proven. The 8×8 number points the other way: black wins less than half.

Why this is plausible rather than a bug: in Anti-Othello the *last* move is the
one that decides how many discs you are stuck with. Moving first on a large
board means you are more often the one forced to play when the board is nearly
full. On a 4×4 board the game is short enough that the tempo advantage dominates
instead.

Caveat: the 8×8 ladder is played by bots of very different strength, and colour
assignment is balanced per pairing, so the aggregate is not confounded by
pairing — but it *is* an average over heterogeneous players. A stronger claim
would need a self-play experiment with a single strong bot, which is worth doing
and is not done here. **[conjecture]**

---

## 2. Does classic Othello strategy transfer?

**No, and the inversion is not a sign flip. [measured]**

`V2 Greedy Winner` maximises its own disc count — correct in Othello, wrong here.
It finished **last on the 8×8 ladder with a 0.156 score rate** and an average of
41.5 own discs (the worst possible profile). On `standard-8` the same bot scores
0.188, because it is a one-ply maximiser playing against search.

More informative is the corner result.

**Taking the first corner loses 82% of the time. [measured, n = 437 games that contain a corner]**

| First corner taker | Rate |
|---|---|
| wins | 15.1% |
| draws | 2.8% |
| loses | **82.2%** |

A corner cannot be flipped. In Othello that is the definition of a good disc; in
Anti-Othello it is the definition of a disc you will still own at the end. The
effect is large and consistent across every board size.

The causal story is *not* purely "corners are bad". There is a selection effect:
corners become available precisely when a player is being forced to capture, so
the first corner taker is often already losing. The honest reading is that the
correlation is both a consequence of bad positions and a cause of bad finals.
The platform's corner-poison bot exploits the *forcing* half of that, which is
why it wins on small boards (§4).

---

## 3. Is naive misère greed dominant?

**No. [measured, two independent samples]**

"Play the move that leaves you with the fewest discs" is the obvious heuristic.
It does not work.

`V1 Greedy Loser` on the 8×8 ladder: **0.350** overall, and **0.500** against
`V0 Random` over 8 games.

A dedicated head-to-head experiment with 12 games per opponent
(`scripts/research_experiments.py --what greedy`):

| Opponent | Greedy loser score |
|---|---|
| random | 0.417 |
| greedy-winner | 0.583 |
| corner-poison | 0.583 |
| mobility-controller | 0.417 |
| positional | 0.083 |

It is not better than random. It may be worse.

Why one-ply greed fails: the quantity you want to minimise is your disc count
*at the end*, and the end is decided by who is forced to move when the board is
nearly full. Greedy play improves the current count while destroying the
structure that controls the endgame — it flips few discs, which leaves the
opponent with a large stable mass and leaves you with many mobile discs that
will be captured back later.

This is the single most useful negative result in the project: it rules out the
degenerate "the game is trivial, just don't flip" hypothesis.

---

## 4. Board size changes which strategy wins. [measured]

Top of each ladder:

| Board | Winner | Score | Runner-up |
|---|---|---|---|
| 4×4 | V3 Corner Poison | 0.733 | V8 Endgame Solver 0.542 |
| 6×6 | V3 Corner Poison | 0.883 | V4 Mobility 0.550 |
| 8×8 | VX Evolution | 0.969 | V6 Minimax 0.856 |
| 10×10 | V3 Corner Poison | 0.875 | V1 Greedy Loser 0.588 |
| 12×12 | V3 Corner Poison | 0.917 | V5 Positional 0.767 |

Corner Poison wins on 4×4, 6×6, 10×10 and 12×12, but only manages 0.512 on 8×8.
The interpretation that fits: on boards where the game is short or where
stability dominates, forcing the opponent to take permanent discs is decisive.
On 8×8 there is enough room for a search bot to convert the resulting position,
so the trap alone is not enough.

The 8×8 ladder is also the only one with strong search bots in it, which is a
confound worth naming: Corner Poison's 8×8 score is measured against better
opponents, not necessarily a worse board fit.

---

## 5. How much does search depth buy? [measured, n = 18 per depth]

A fixed-depth negamax with identical evaluation, identical opponents
(random, greedy-loser, positional) and identical openings:

| Depth | Score rate | Avg nodes/move | Wall time (18 games) |
|---|---|---|---|
| 1 | 0.722 | 7.6 | 0.6 s |
| 2 | 0.694 | 136.8 | 3.7 s |
| 3 | **0.889** | 397.1 | 10.1 s |
| 4 | **0.944** | 6,459.2 | 159.6 s |

Two things stand out.

**Depth 2 is not better than depth 1.** With n = 18 the difference (0.722 vs
0.694) is well inside noise, so the honest statement is "even depth does not
help", not "even depth hurts". It is nonetheless a real pattern in misère games:
an even-ply search ends on the opponent's move, which evaluates the position
from the wrong side of the parity that decides the endgame. **[conjecture]**

**Depth 4 costs 16× depth 3 for +0.055.** Nodes per move grow 16× and wall time
grows 16×. In pure Python on 8×8, depth 4 is the practical ceiling under a
one-second clock, and the marginal return is small.

This is also why `V6 Minimax` (iterative deepening, ~124 ms/move) beats
`V7 MCTS` (0.275) and `V8 Endgame Solver` (0.263) on the ladder: in a game where
a single forced sequence decides the result, a few plies of exact-ish search beat
a few hundred random rollouts.

---

## 6. Is there non-transitivity? [measured, negative result]

A→B→C→A cycles are a common claim in game AI. With the current sample, **no
stable three-way cycle exists**: the detector requires each edge to have at least
4 games and a score ≥ 0.60, and finds nothing on the 8×8 ladder.

That is not proof of transitivity. It is a statement that at 80 games per bot
the strength ordering is consistent enough that no cycle clears the bar. The
detector is in `arena/export.py::_nontransitivity`, and the threshold is
deliberately conservative; lowering it to 0.55 produces cycles that are almost
certainly noise.

**Practical implication for the evolution lab:** do not train against a single
strongest opponent. The data does not support the idea that beating the champion
implies beating the field — but it also does not support the idea that it
doesn't. The trainer therefore uses a fixed pool of six opponents, which is a
hedge rather than a conclusion.

---

## 7. Does evolution actually improve generalisation?

**Yes, in this instance. [measured]**

24 generations, population 16, 336 games per generation, ~17 minutes on 10
worker processes on one laptop CPU. Fitness is measured only against six
heuristic opponents. Promotion requires beating the incumbent against *held-out*
search bots (`minimax`, `hybrid`) on *held-out* openings.

| Generation | Best training fitness | Held-out validation |
|---|---|---|
| 0 | 0.978 | 0.667 |
| 3 | 0.955 | 0.667 |
| 6 | 0.945 | 0.333 |
| 9 | 0.999 | 0.667 |
| 12 | 1.054 | 0.833 |
| 15 | 1.021 | **1.000** |
| 16 | 1.056 | — |

Training fitness is nearly flat from generation 0 (0.978) — the population starts
competent against heuristics. The interesting movement is in validation, which
is what the promotion gate uses.

The promoted genome (generation 17) then entered the 8×8 ladder fresh and scored
**0.969 over 80 games**, first place, ahead of `V6 Minimax` at 0.856. Head to
head: **6–1–1** against Minimax.

| Bot | Score | Avg own discs | ms/move |
|---|---|---|---|
| VX Evolution | 0.969 | **18.3** | 45 |
| V6 Minimax | 0.856 | 21.2 | 124 |

The evolved bot is stronger *and* cheaper per move. Its evaluation is shallower
(depth 3, endgame horizon 5) than Minimax's iterative deepening, so the gain is
in the weights, not the search.

What it learned, in its own numbers:

| Feature | Weight | Reading |
|---|---|---|
| `disc_diff` | −2.379 | own discs are the liability |
| `corners_own` | −1.486 | never own a corner |
| `stability_own` | −1.358 | never own a stable disc |
| `corners_opp` | +1.100 | the opponent should own corners |
| `stability_opp` | +1.010 | the opponent should own stable discs |
| `edges_own` | −0.673 | edges are mini-corners |
| `opp_mobility` | −0.679 | *negative* — see below |

The last one is the surprise. The hand-written bots assume more opponent
mobility is good (it means they are forced to move). Evolution says the opposite:
it prefers to *restrict* the opponent's mobility. That is either a genuine
insight or a symptom of training against weak opponents that cannot exploit
being given moves. Given that it transferred to a 0.969 ladder score against
search bots, the first reading is better supported — but it is exactly the kind
of claim that needs a dedicated experiment, not a correlation. **[conjecture]**

Sample-size honesty: validation at generation 15 is 6 games. Six games is enough
to gate a promotion and not enough to establish a rating. The ladder result (80
games) is the stronger evidence, and it agrees.

---

## 8. Draws

| Ruleset | Draw rate |
|---|---|
| anti-4 | 7.1% |
| anti-6 | 4.3% |
| anti-8 | 2.7% |
| anti-10 | 0.8% |
| anti-12 | 1.1% |
| standard-8 | 2.1% |

Draws are rare and become rarer with board size. Equal disc counts are a narrow
target, and the endgame usually resolves one way. This matters for rating: with
a 3% draw rate, Elo's draw handling barely moves the table.

---

## 9. What the data does not show

Stated plainly, because a research note that only lists successes is not useful:

1. **No proof that 8×8 anti-Othello is deep.** We have strong bots and a
   non-trivial strategy landscape, but "deep" would require either a solved
   game or a much larger study of strategy diversity. What we can say is that
   the game is *not* degenerate: naive greed fails, the objective inverts
   classic strategy, and search depth pays.
2. **No transitivity result.** No cycles found is not the same as transitivity.
3. **No causal claim about corners.** The 82.2% figure is correlational and
   confounded by selection, as described in §2.
4. **No human baseline.** Every number here is bot-versus-bot. Whether a human
   finds Anti-Othello interesting is not measured.
5. **Small samples in places.** 4×4 and 12×12 ladders have 30–60 games per bot.
   The depth study has 18 games per depth. Treat differences under ~0.08 as
   unresolved at these sizes.
6. **One training run.** The evolution result is a single 24-generation run with
   one seed. Reproducing it with different seeds is the obvious next step and is
   not done.

---

## 10. Reproducing all of it

```bash
python -m pip install -e ".[dev]"

# exhaustive 4x4 solve + state space
python scripts/research_experiments.py --what 4x4

# depth study (about 3 minutes)
python scripts/research_experiments.py --what depth

# greedy dominance (about 1 minute)
python scripts/research_experiments.py --what greedy

# rebuild the database from the committed game archive
python -m arena.cli --db /tmp/rebuilt.db db-import --path data/public/games.jsonl
python -m arena.cli --db /tmp/rebuilt.db stats --top 11

# regenerate every table in this document from the rebuilt database
python -m arena.cli --db /tmp/rebuilt.db export --out /tmp/site-data
```

All seeds are fixed in the scripts. The 4×4 solve is exact and takes under a
second; if it disagrees with the value above, either the engine changed or the
script did, and `tests/test_engine.py` will tell you which.
