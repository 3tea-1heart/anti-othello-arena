"""Tournament scheduling: determinism, colour balance, resume, dedupe."""

from __future__ import annotations

import pytest

from arena.db import Database
from arena.tournament import Job, TournamentSpec, build_jobs, round_robin_pairs, run_jobs


def spec(**kw) -> TournamentSpec:
    base = dict(
        name="test", rules_id="anti-8", bots=["random", "greedy-loser", "positional"],
        format="round-robin", opening_count=2, time_per_move_ms=40,
        seed=7, workers=1,
    )
    base.update(kw)
    return TournamentSpec(**base)


def test_round_robin_pairs_are_complete_and_unique():
    pairs = round_robin_pairs(["a", "b", "c", "d"])
    assert len(pairs) == 6
    assert len({frozenset(p) for p in pairs}) == 6
    for a, b in pairs:
        assert a < b  # canonical order


def test_jobs_are_deterministic():
    a = [j.game_id for j in build_jobs(spec())]
    b = [j.game_id for j in build_jobs(spec())]
    assert a == b
    assert len(a) == len(set(a)), "job ids must be unique"


def test_colours_are_balanced_for_every_opening():
    jobs = build_jobs(spec(bots=["random", "greedy-loser"]))
    by_opening: dict[str, list[Job]] = {}
    for j in jobs:
        by_opening.setdefault(str(j.opening_key), []).append(j)
    for opening, group in by_opening.items():
        assert len(group) == 2, f"opening {opening} should be played twice"
        assert {j.black for j in group} == {"random", "greedy-loser"}
        assert {j.white for j in group} == {"random", "greedy-loser"}
        assert group[0].black != group[1].black


def test_gauntlet_pairs_the_anchor_with_everyone():
    jobs = build_jobs(spec(format="gauntlet", bots=["positional", "random", "greedy-loser"]))
    anchors = {j.black for j in jobs} | {j.white for j in jobs}
    assert "positional" in anchors
    for j in jobs:
        assert "positional" in (j.black, j.white)


def test_pairs_format_requires_two_bots():
    with pytest.raises(ValueError):
        build_jobs(spec(format="pairs"))


def test_unknown_format_is_rejected():
    with pytest.raises(ValueError):
        build_jobs(spec(format="nonsense"))


def test_run_jobs_writes_games_and_resume_skips_them(tmp_path):
    db = Database(tmp_path / "t.db")
    s = spec(bots=["random", "greedy-loser"], opening_count=1, time_per_move_ms=30)
    jobs = build_jobs(s)
    assert len(jobs) == 4  # 2 openings (classic + 1 random) x 2 colours
    first = run_jobs(s, jobs, db, resume=False)
    assert first["played"] == 4
    assert first["failed"] == 0
    assert db.counts()["games"] == 4

    second = run_jobs(s, jobs, db, resume=True)
    assert second["played"] == 0
    assert second["skipped_existing"] == 4
    assert db.counts()["games"] == 4
    db.close()


def test_integrity_check_passes_on_fresh_data(tmp_path):
    db = Database(tmp_path / "t.db")
    s = spec(bots=["random", "greedy-loser"], opening_count=0, time_per_move_ms=30)
    run_jobs(s, build_jobs(s), db, resume=False)
    assert db.integrity_check() == []
    db.close()


def test_max_games_caps_the_schedule():
    jobs = build_jobs(spec(max_games=3))
    assert len(jobs) == 3


def test_double_round_robin_plays_more_than_single():
    single = build_jobs(spec(format="round-robin"))
    double = build_jobs(spec(format="double-round-robin"))
    assert len(double) > len(single)
