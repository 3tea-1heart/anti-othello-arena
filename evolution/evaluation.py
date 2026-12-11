"""Candidate evaluation and promotion.

The rule this module enforces: **training fitness never promotes anything.**
A candidate is only promoted after it beats the incumbent on held-out opponents
with held-out openings, under the same clock, with colours swapped and the
sample size reported.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any

from .genome import Genome
from .trainer import (
    TEST_OPPONENTS,
    TEST_SEED_BASE,
    TRAIN_OPPONENTS,
    TRAIN_SEED_BASE,
    VALIDATION_OPPONENTS,
    VALIDATION_SEED_BASE,
    TrainConfig,
    evaluate_population,
)

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL_GENOME = ROOT / "bots" / "official" / "evolution" / "genome.json"
CHAMPION_LOG = ROOT / "data" / "runs" / "champions.json"


def _score(genome: Genome, cfg: TrainConfig, opponents: tuple[str, ...], seed_base: int) -> dict[str, Any]:
    res = evaluate_population([genome], cfg, opponents=list(opponents),
                              seed_base=seed_base, opening_count=4)[0]
    return {
        "score_rate": res["score_rate"],
        "games": res["games"],
        "wins": res["wins"],
        "draws": res["draws"],
        "losses": res["losses"],
        "per_opponent": res["per_opponent"],
        "violations": res["violations"],
        "seed_base": seed_base,
    }


def evaluate_candidate(
    path: Path | str,
    *,
    rules_id: str = "anti-8",
    games: int = 40,
    time_per_move_ms: int = 80,
    seed: int = 99,
    verbose: bool = False,
) -> dict[str, Any]:
    """Three-way report: training, validation and test pools."""
    genome = Genome.load(path)
    cfg = TrainConfig(
        rules_id=rules_id, time_per_move_ms=time_per_move_ms, seed=seed,
        games_per_eval=max(2, games // 12), workers=1,
    )
    report: dict[str, Any] = {
        "genome": genome.to_dict(),
        "rules_id": rules_id,
        "time_per_move_ms": time_per_move_ms,
    }
    for label, pool, base in (
        ("train", TRAIN_OPPONENTS, TRAIN_SEED_BASE),
        ("validation", VALIDATION_OPPONENTS, VALIDATION_SEED_BASE),
        ("test", TEST_OPPONENTS, TEST_SEED_BASE),
    ):
        t0 = time.perf_counter()
        report[label] = _score(genome, cfg, pool, base)
        report[label]["elapsed_s"] = round(time.perf_counter() - t0, 1)
        if verbose:
            r = report[label]
            print(f"  {label:11s} score={r['score_rate']:.3f} "
                  f"({r['wins']}W {r['draws']}D {r['losses']}L over {r['games']} games)")
    report["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return report


def _load_incumbent() -> Genome:
    if OFFICIAL_GENOME.exists():
        return Genome.load(OFFICIAL_GENOME)
    return Genome.seed(0)


def promote(
    candidate_path: Path | str,
    *,
    min_score: float = 0.55,
    margin: float = 0.0,
    rules_id: str = "anti-8",
    games: int = 24,
    time_per_move_ms: int = 80,
    seed: int = 4242,
    verbose: bool = False,
) -> bool:
    """Promote only if the candidate beats the incumbent on held-out data."""
    candidate = Genome.load(candidate_path)
    incumbent = _load_incumbent()
    cfg = TrainConfig(rules_id=rules_id, time_per_move_ms=time_per_move_ms,
                      seed=seed, games_per_eval=max(2, games // 8), workers=1)

    if verbose:
        print(f"incumbent {incumbent.name} ({incumbent.hash})")
        print(f"candidate {candidate.name} ({candidate.hash})")
    cand_val = _score(candidate, cfg, VALIDATION_OPPONENTS, VALIDATION_SEED_BASE)
    inc_val = _score(incumbent, cfg, VALIDATION_OPPONENTS, VALIDATION_SEED_BASE)
    cand_test = _score(candidate, cfg, TEST_OPPONENTS, TEST_SEED_BASE)

    decision = {
        "candidate": candidate.to_dict(),
        "incumbent": incumbent.to_dict(),
        "candidate_validation": cand_val,
        "incumbent_validation": inc_val,
        "candidate_test": cand_test,
        "min_score": min_score,
        "margin": margin,
        "promoted": False,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if verbose:
        print(f"  candidate validation {cand_val['score_rate']:.3f} vs "
              f"incumbent {inc_val['score_rate']:.3f}")
        print(f"  candidate test       {cand_test['score_rate']:.3f}")

    ok = (
        cand_val["score_rate"] >= min_score
        and cand_val["score_rate"] >= inc_val["score_rate"] + margin
        and cand_val["games"] >= 4
    )
    decision["promoted"] = ok
    decision["reason"] = (
        "beat the incumbent on held-out validation"
        if ok else
        "did not clear the promotion bar; the incumbent stays champion"
    )

    CHAMPION_LOG.parent.mkdir(parents=True, exist_ok=True)
    history = []
    if CHAMPION_LOG.exists():
        try:
            history = json.loads(CHAMPION_LOG.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            history = []
    history.append(decision)
    CHAMPION_LOG.write_text(json.dumps(history, indent=1), encoding="utf-8")

    if not ok:
        if verbose:
            print("  -> NOT promoted:", decision["reason"])
        return False

    # archive the old champion before overwriting anything
    champ_dir = ROOT / "data" / "runs" / "champions"
    champ_dir.mkdir(parents=True, exist_ok=True)
    if OFFICIAL_GENOME.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        shutil.copy2(OFFICIAL_GENOME, champ_dir / f"genome-{incumbent.hash}-{stamp}.json")
    candidate.name = f"Evolution-G{candidate.generation:04d}"
    candidate.save(OFFICIAL_GENOME)
    if verbose:
        print(f"  -> promoted; champion is now {candidate.name} ({candidate.hash})")
    return True
