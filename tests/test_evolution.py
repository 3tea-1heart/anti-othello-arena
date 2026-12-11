"""Evolution lab: genome algebra, checkpointing, training and promotion."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from evolution.genome import (
    SEARCH_BOUNDS,
    WEIGHT_BOUNDS,
    Genome,
    GenomeBot,
)
from evolution.trainer import RunState, TrainConfig, train


def test_seed_genome_is_valid_and_stable():
    g = Genome.seed(3)
    assert set(g.weights) == set(WEIGHT_BOUNDS)
    assert g.name == "Evolution-G0003"
    assert g.hash == Genome.seed(3).hash


def test_roundtrip_through_json():
    g = Genome.random(random.Random(1), 5)
    again = Genome.from_dict(json.loads(json.dumps(g.to_dict())))
    assert again.weights == pytest.approx(g.weights)
    assert again.hash == g.hash


def test_mutation_stays_inside_bounds():
    rng = random.Random(9)
    g = Genome.seed()
    for _ in range(30):
        g = g.mutated(rng, rate=1.0, scale=1.5)
    for k, (lo, hi) in WEIGHT_BOUNDS.items():
        assert lo <= g.weights[k] <= hi, k
    assert SEARCH_BOUNDS["depth"][0] <= g.search["depth"] <= SEARCH_BOUNDS["depth"][1]
    assert 3 <= g.search["endgame_empties"] <= 12


def test_crossover_inherits_from_both_parents():
    rng = random.Random(2)
    a = Genome.random(rng, 1)
    b = Genome.random(rng, 2)
    child = Genome.crossover(a, b, rng)
    for k in WEIGHT_BOUNDS:
        lo = min(a.weights[k], b.weights[k]) - 1e-9
        hi = max(a.weights[k], b.weights[k]) + 1e-9
        assert lo <= child.weights[k] <= hi
    assert set(child.parents) == {a.hash, b.hash}


def test_distance_is_zero_for_identical_and_positive_otherwise():
    a = Genome.seed()
    assert a.distance(Genome.seed()) == pytest.approx(0.0)
    b = a.mutated(random.Random(3), rate=1.0, scale=1.0)
    assert a.distance(b) > 0.0


def test_genome_bot_returns_a_legal_move():
    from arena.botapi import BotState
    from engine.core import BLACK, Position

    pos = Position.start(8)
    state = BotState(
        position=pos, you=BLACK, legal=tuple(pos.legal_moves()), move_ms=60,
        total_ms=6000, remaining_ms=6000, objective={"objective": "anti"},
        move_no=0, seed=1,
    )
    mv = GenomeBot(Genome.seed(), time_ms=60).choose(state)
    assert mv in state.legal


def test_run_state_roundtrip():
    st = RunState(generation=4, population=[Genome.seed(4), Genome.random(random.Random(1), 4)])
    again = RunState.from_dict(json.loads(json.dumps(st.to_dict())))
    assert again.generation == 4
    assert len(again.population) == 2
    assert again.population[0].hash == st.population[0].hash


def test_training_runs_checkpoints_and_resumes(tmp_path, monkeypatch):
    """A tiny real training run: two generations, two genomes, one game each."""
    import evolution.trainer as trainer

    monkeypatch.setattr(trainer, "RUNS_DIR", tmp_path / "runs")
    cfg = TrainConfig(
        generations=2, population=3, games_per_eval=1, workers=1,
        time_per_move_ms=20, seed=5, run_name="unit",
        opponents=("random", "greedy-loser"), validate_every=0,
        budget_seconds=180,
    )
    summary = train(cfg, verbose=False)
    assert summary["generations_completed"] == 2
    assert len(summary["history"]) == 2
    assert summary["best"] is not None

    run_dir = tmp_path / "runs" / "unit"
    assert (run_dir / "state.json").exists()
    assert (run_dir / "summary.json").exists()
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert state["generation"] == 2
    assert len(state["population"]) == 3

    # resume for one more generation from the checkpoint
    cfg2 = TrainConfig(
        generations=3, population=3, games_per_eval=1, workers=1,
        time_per_move_ms=20, seed=5, run_name="unit", resume=True,
        opponents=("random", "greedy-loser"), validate_every=0,
        budget_seconds=180,
    )
    summary2 = train(cfg2, verbose=False)
    assert summary2["generations_completed"] == 3
    assert len(summary2["history"]) == 3


def test_training_respects_the_time_budget(tmp_path, monkeypatch):
    import evolution.trainer as trainer

    monkeypatch.setattr(trainer, "RUNS_DIR", tmp_path / "runs")
    cfg = TrainConfig(
        generations=50, population=2, games_per_eval=1, workers=1,
        time_per_move_ms=20, seed=1, run_name="budget",
        opponents=("random",), validate_every=0, budget_seconds=0.001,
    )
    summary = train(cfg, verbose=False)
    assert summary["generations_completed"] < 50


def test_hall_of_fame_keeps_best_genomes(tmp_path, monkeypatch):
    import evolution.trainer as trainer

    monkeypatch.setattr(trainer, "RUNS_DIR", tmp_path / "runs")
    cfg = TrainConfig(
        generations=2, population=3, games_per_eval=1, workers=1,
        time_per_move_ms=20, seed=11, run_name="hof",
        opponents=("random", "greedy-winner"), validate_every=0,
        hall_of_fame_size=2, budget_seconds=180,
    )
    train(cfg, verbose=False)
    state = json.loads((tmp_path / "runs" / "hof" / "state.json").read_text(encoding="utf-8"))
    assert 1 <= len(state["hall_of_fame"]) <= 2
    fits = [h["fitness"] for h in state["hall_of_fame"]]
    assert fits == sorted(fits, reverse=True)


def test_promotion_refuses_a_weaker_candidate(tmp_path, monkeypatch):
    import evolution.evaluation as ev

    weak = Genome.seed()
    weak.weights = {k: -v for k, v in weak.weights.items()}   # deliberately bad
    candidate = tmp_path / "weak.json"
    weak.save(candidate)

    monkeypatch.setattr(ev, "OFFICIAL_GENOME", tmp_path / "official.json")
    monkeypatch.setattr(ev, "CHAMPION_LOG", tmp_path / "champions.json")
    Genome.seed().save(tmp_path / "official.json")

    ok = ev.promote(candidate, min_score=0.9, games=4, time_per_move_ms=20, seed=1)
    assert ok is False
    log = json.loads((tmp_path / "champions.json").read_text(encoding="utf-8"))
    assert log[-1]["promoted"] is False
    assert "incumbent stays champion" in log[-1]["reason"]
