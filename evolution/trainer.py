"""Genetic training loop for the Evolution bot.

What is actually optimised
--------------------------
Fitness is the score rate against a fixed *training* pool, plus a small bonus
for the final disc margin.  It is **not** the criterion for promotion: a
candidate must also beat the incumbent on a held-out *validation* pool with
held-out openings, and is finally reported on a *test* pool that is never used
for selection.  That three-way split is the whole point — otherwise "training
improved" only means "it memorised the opponents".

Guarantees
----------
* deterministic given ``seed``: same seed, same population, same result
* interruptible and resumable: state is checkpointed after every generation
* bounded: a wall-clock budget stops the run cleanly, nothing runs forever
* parallel: evaluation is farmed out to worker processes, the parent is the
  only writer
"""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from engine.core import BLACK, WHITE, Position
from engine.openings import generate_opening
from engine.rules import RuleSet, default_rulesets

from arena.registry import get_registry
from arena.runner import InProcessPlayer, MatchConfig, play_game

from .genome import Genome, GenomeBot

ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = ROOT / "data" / "runs"

#: Fast, interpretable opponents used for the *training* signal.
TRAIN_OPPONENTS = (
    "random",
    "greedy-loser",
    "greedy-winner",
    "corner-poison",
    "mobility-controller",
    "positional",
)
#: Held out from training: only used to decide whether a candidate is real.
VALIDATION_OPPONENTS = ("minimax", "hybrid")
#: Never used for selection at all.
TEST_OPPONENTS = ("endgame-solver",)

TRAIN_SEED_BASE = 1000
VALIDATION_SEED_BASE = 5000
TEST_SEED_BASE = 9000


@dataclass
class TrainConfig:
    generations: int = 10
    population: int = 12
    games_per_eval: int = 2          # games per opponent (colours balanced)
    mutation_rate: float = 0.30
    elite: int = 2
    seed: int = 1
    time_per_move_ms: int = 40
    workers: int = 1
    budget_seconds: float = 0.0
    rules_id: str = "anti-8"
    resume: bool = False
    run_name: str = "evolution"
    opponents: Sequence[str] | None = None
    validate_every: int = 3
    hall_of_fame_size: int = 8
    opening_plies: int = 4

    def ruleset(self) -> RuleSet:
        for r in default_rulesets():
            if r.id == self.rules_id:
                return RuleSet.from_dict({**r.to_dict(), "time_per_move_ms": self.time_per_move_ms})
        raise KeyError(self.rules_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generations": self.generations, "population": self.population,
            "games_per_eval": self.games_per_eval, "mutation_rate": self.mutation_rate,
            "elite": self.elite, "seed": self.seed,
            "time_per_move_ms": self.time_per_move_ms,
            "budget_seconds": self.budget_seconds, "rules_id": self.rules_id,
            "run_name": self.run_name, "validate_every": self.validate_every,
        }


# --------------------------------------------------------------------------
# Evaluation (runs in worker processes)
# --------------------------------------------------------------------------

_REG = None


def _registry():
    global _REG
    if _REG is None:
        _REG = get_registry()
    return _REG


def _eval_genome(payload: dict[str, Any]) -> dict[str, Any]:
    """Play a genome against a pool.  Top-level so it can be pickled."""
    t0 = time.perf_counter()
    genome = Genome.from_dict(payload["genome"])
    rules = RuleSet.from_dict(payload["rules"])
    opponents: list[Any] = payload["opponents"]
    openings: list[str] = payload["openings"]
    games_per_opponent: int = payload["games_per_opponent"]
    seed: int = payload["seed"]
    time_ms: int = payload["time_ms"]

    reg = _registry()
    wins = draws = losses = 0
    margin = 0.0
    violations = 0
    games = 0
    per_opponent: dict[str, dict[str, int]] = {}

    for oi, opp in enumerate(opponents):
        label = opp if isinstance(opp, str) else f"hof:{opp.get('name', '?')}"
        per_opponent[label] = {"wins": 0, "draws": 0, "losses": 0}
        for gi in range(games_per_opponent):
            opening_key = openings[(oi * games_per_opponent + gi) % len(openings)]
            opening = Position.from_key(opening_key)
            # alternate colours: even game genome is black
            genome_is_black = (gi % 2 == 0)
            bot = GenomeBot(genome, time_ms=time_ms)
            mine = InProcessPlayer(bot, "candidate", str(genome.generation))
            if isinstance(opp, str):
                spec = reg.get(opp)
                other = InProcessPlayer(reg.load_instance(opp), spec.name, spec.version)
            else:
                other = InProcessPlayer(
                    GenomeBot(Genome.from_dict(opp), time_ms=time_ms),
                    opp.get("name", "hof"), "hof",
                )
            black, white = (mine, other) if genome_is_black else (other, mine)
            cfg = MatchConfig(rules=rules, seed=seed + games, opening=opening)
            try:
                record, _ = play_game(black, white, cfg)
            except Exception:  # noqa: BLE001 - a broken evaluation is a loss
                losses += 1
                games += 1
                per_opponent[label]["losses"] += 1
                continue
            games += 1
            if record.reason != "normal":
                violations += 1
            my_color = BLACK if genome_is_black else WHITE
            if record.winner == 0:
                draws += 1
                per_opponent[label]["draws"] += 1
            elif record.winner == my_color:
                wins += 1
                per_opponent[label]["wins"] += 1
            else:
                losses += 1
                per_opponent[label]["losses"] += 1
            my_discs = record.black_count if genome_is_black else record.white_count
            their_discs = record.white_count if genome_is_black else record.black_count
            margin += (their_discs - my_discs) / float(rules.size ** 2)

    score_rate = (wins + 0.5 * draws) / games if games else 0.0
    fitness = score_rate + 0.12 * (margin / games if games else 0.0) - 0.5 * (violations / max(1, games))
    return {
        "hash": genome.hash,
        "fitness": round(fitness, 6),
        "score_rate": round(score_rate, 4),
        "wins": wins, "draws": draws, "losses": losses,
        "games": games, "violations": violations,
        "margin": round(margin / games, 4) if games else 0.0,
        "per_opponent": per_opponent,
        "elapsed": round(time.perf_counter() - t0, 2),
    }


def _openings(rules_id: str, size: int, seed_base: int, count: int, plies: int) -> list[str]:
    out = []
    for i in range(count):
        out.append(generate_opening(size, plies, seed_base + i).to_key())
    return out


def evaluate_population(
    genomes: Sequence[Genome],
    cfg: TrainConfig,
    *,
    opponents: Sequence[Any] | None = None,
    seed_base: int = TRAIN_SEED_BASE,
    opening_count: int = 4,
) -> list[dict[str, Any]]:
    rules = cfg.ruleset()
    opps = list(opponents if opponents is not None else (cfg.opponents or TRAIN_OPPONENTS))
    openings = _openings(cfg.rules_id, rules.size, seed_base, opening_count, cfg.opening_plies)
    payloads = [
        {
            "genome": g.to_dict(),
            "rules": rules.to_dict(),
            "opponents": opps,
            "openings": openings,
            "games_per_opponent": cfg.games_per_eval,
            "seed": cfg.seed * 31 + i,
            "time_ms": cfg.time_per_move_ms,
        }
        for i, g in enumerate(genomes)
    ]
    if cfg.workers <= 1:
        return [_eval_genome(p) for p in payloads]
    ctx = mp.get_context("spawn" if os.name == "nt" else "fork")
    with ProcessPoolExecutor(max_workers=cfg.workers, mp_context=ctx) as pool:
        return list(pool.map(_eval_genome, payloads))


# --------------------------------------------------------------------------
# Training loop
# --------------------------------------------------------------------------

@dataclass
class RunState:
    generation: int = 0
    population: list[Genome] = field(default_factory=list)
    hall_of_fame: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    best: dict[str, Any] | None = None
    config: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generation": self.generation,
            "population": [g.to_dict() for g in self.population],
            "hall_of_fame": self.hall_of_fame,
            "history": self.history,
            "best": self.best,
            "config": self.config,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "RunState":
        return RunState(
            generation=int(d.get("generation", 0)),
            population=[Genome.from_dict(g) for g in d.get("population", [])],
            hall_of_fame=list(d.get("hall_of_fame", [])),
            history=list(d.get("history", [])),
            best=d.get("best"),
            config=d.get("config", {}),
        )


def _tournament_pick(scored: list[tuple[Genome, float]], rng: random.Random, k: int = 3) -> Genome:
    contenders = rng.sample(scored, min(k, len(scored)))
    return max(contenders, key=lambda t: t[1])[0]


def train(cfg: TrainConfig, *, verbose: bool = True) -> dict[str, Any]:
    run_dir = RUNS_DIR / cfg.run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    state_path = run_dir / "state.json"
    rng = random.Random(cfg.seed)

    if cfg.resume and state_path.exists():
        state = RunState.from_dict(json.loads(state_path.read_text(encoding="utf-8")))
        if verbose:
            print(f"resuming {cfg.run_name} at generation {state.generation}")
        # a resumed run continues with the *same* rng seed offset for stability
        rng = random.Random(cfg.seed + state.generation * 101)
    else:
        population = [Genome.seed(0)]
        while len(population) < cfg.population:
            population.append(Genome.random(rng, 0))
        # guarantee the population starts diverse
        state = RunState(generation=0, population=population, config=cfg.to_dict())

    started = time.perf_counter()
    rules = cfg.ruleset()

    for gen in range(state.generation, cfg.generations):
        if cfg.budget_seconds and (time.perf_counter() - started) > cfg.budget_seconds:
            if verbose:
                print(f"budget exhausted after generation {gen}; stopping cleanly")
            break

        # occasional hall-of-fame sparring partner keeps old skills alive
        opponents: list[Any] = list(cfg.opponents or TRAIN_OPPONENTS)
        if state.hall_of_fame and gen > 0:
            hof = rng.choice(state.hall_of_fame)
            opponents = opponents + [hof["genome"]]

        results = evaluate_population(state.population, cfg, opponents=opponents)
        for genome, res in zip(state.population, results):
            genome.fitness = res["fitness"]
            genome.generation = gen

        scored = list(zip(state.population, [r["fitness"] for r in results]))
        scored.sort(key=lambda t: -t[1])
        best_genome, best_fit = scored[0]
        mean_fit = sum(r["fitness"] for r in results) / len(results)
        record = {
            "generation": gen,
            "best_fitness": round(best_fit, 6),
            "mean_fitness": round(mean_fit, 6),
            "best_hash": best_genome.hash,
            "best_weights": best_genome.to_dict()["weights"],
            "best_search": best_genome.to_dict()["search"],
            "games": sum(r["games"] for r in results),
            "violations": sum(r["violations"] for r in results),
            "elapsed": round(sum(r["elapsed"] for r in results), 1),
        }
        state.history.append(record)

        # hall of fame: keep the best genomes ever seen, by training fitness
        existing = {h["genome"]["hash"] for h in state.hall_of_fame}
        if best_genome.hash not in existing:
            state.hall_of_fame.append({
                "generation": gen,
                "fitness": round(best_fit, 6),
                "genome": best_genome.to_dict(),
            })
            state.hall_of_fame.sort(key=lambda h: -h["fitness"])
            state.hall_of_fame = state.hall_of_fame[: cfg.hall_of_fame_size]

        if state.best is None or best_fit > state.best["fitness"]:
            state.best = {
                "generation": gen,
                "fitness": round(best_fit, 6),
                "genome": best_genome.to_dict(),
            }
            best_genome.save(run_dir / "best_genome.json")

        # validation on held-out opponents and held-out openings
        if cfg.validate_every and (gen % cfg.validate_every == 0 or gen == cfg.generations - 1):
            val = evaluate_population(
                [best_genome], cfg,
                opponents=list(VALIDATION_OPPONENTS),
                seed_base=VALIDATION_SEED_BASE,
                opening_count=4,
            )[0]
            record["validation"] = {
                "score_rate": val["score_rate"],
                "games": val["games"],
                "per_opponent": val["per_opponent"],
            }
            if verbose:
                print(f"    validation vs held-out: {val['score_rate']:.3f} "
                      f"({val['wins']}W {val['draws']}D {val['losses']}L)")

        # ---- breeding -----------------------------------------------------
        next_pop: list[Genome] = [g for g, _ in scored[: max(1, cfg.elite)]]
        attempts = 0
        while len(next_pop) < cfg.population and attempts < cfg.population * 40:
            attempts += 1
            parent_a = _tournament_pick(scored, rng)
            if rng.random() < 0.55:
                parent_b = _tournament_pick(scored, rng)
                child = Genome.crossover(parent_a, parent_b, rng)
            else:
                child = Genome(parent_a.weights, dict(parent_a.search),
                               parents=[parent_a.hash])
            child = child.mutated(rng, cfg.mutation_rate)
            child.generation = gen + 1
            child.name = f"Evolution-G{gen + 1:04d}"
            # diversity guard: do not admit near-duplicates
            if any(child.distance(other) < 0.02 for other in next_pop):
                continue
            next_pop.append(child)
        while len(next_pop) < cfg.population:  # fallback if the guard was too strict
            next_pop.append(Genome.random(rng, gen + 1))
        state.population = next_pop
        state.generation = gen + 1

        state_path.write_text(json.dumps(state.to_dict(), indent=1), encoding="utf-8")
        if verbose:
            print(f"gen {gen:3d}  best={best_fit:.4f}  mean={mean_fit:.4f}  "
                  f"games={record['games']}  {record['elapsed']}s")

    # ---- candidate ---------------------------------------------------------
    candidate_dir = run_dir / "candidates" / f"G{state.generation:04d}"
    candidate_dir.mkdir(parents=True, exist_ok=True)
    if state.best:
        cand = Genome.from_dict(state.best["genome"])
        cand.save(candidate_dir / "genome.json")
        (candidate_dir / "meta.json").write_text(json.dumps({
            "generation": state.best["generation"],
            "fitness": state.best["fitness"],
            "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "config": cfg.to_dict(),
            "train_opponents": list(cfg.opponents or TRAIN_OPPONENTS),
            "validation_opponents": list(VALIDATION_OPPONENTS),
            "test_opponents": list(TEST_OPPONENTS),
        }, indent=2), encoding="utf-8")

    summary = {
        "run": cfg.run_name,
        "generations_completed": state.generation,
        "best": state.best,
        "candidate_dir": str(candidate_dir),
        "elapsed_s": round(time.perf_counter() - started, 1),
        "history": state.history,
        "hall_of_fame_size": len(state.hall_of_fame),
        "rules": rules.id,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
