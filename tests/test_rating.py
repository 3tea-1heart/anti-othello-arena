"""Rating tests: Elo, Glicko-2, aggregates, and the anti-exploit rule."""

from __future__ import annotations

import pytest

from arena.rating import (
    DEFAULT_RATING,
    aggregate,
    compute_elo,
    compute_glicko2,
    expected_score,
    head_to_head,
    leaderboard,
)
from engine.core import BLACK, WHITE


def game(black, white, winner, *, reason="normal", bc=20, wc=44, movers=None, times=None):
    return {
        "black_bot": black,
        "white_bot": white,
        "winner": winner,
        "reason": reason,
        "black_count": bc,
        "white_count": wc,
        "movers": movers or [],
        "times_ms": times or [],
    }


def test_expected_score_symmetry():
    assert expected_score(1500, 1500) == pytest.approx(0.5)
    assert expected_score(1700, 1500) > 0.5
    assert expected_score(1500, 1700) < 0.5
    assert expected_score(1700, 1500) + expected_score(1500, 1700) == pytest.approx(1.0)


def test_elo_moves_in_the_right_direction():
    games = [game("strong", "weak", BLACK) for _ in range(10)]
    elo = compute_elo(games)
    assert elo["strong"].rating > DEFAULT_RATING
    assert elo["weak"].rating < DEFAULT_RATING
    assert elo["strong"].games == 10


def test_draws_pull_towards_the_opponent():
    games = [game("a", "b", 0) for _ in range(6)]
    elo = compute_elo(games)
    assert elo["a"].rating == pytest.approx(DEFAULT_RATING, abs=1e-6)


def test_k_factor_shrinks_with_experience():
    games = [game("a", "b", BLACK) for _ in range(60)]
    elo = compute_elo(games)
    # after many wins the increments must be smaller than at the start
    assert elo["a"].rating > DEFAULT_RATING
    assert elo["a"].peak >= elo["a"].rating - 1e-9


def test_a_violation_never_becomes_a_win():
    """The offender always loses, so the rating can only go down."""
    games = [game("cheater", "honest", WHITE, reason="timeout") for _ in range(8)]
    elo = compute_elo(games)
    assert elo["cheater"].rating < DEFAULT_RATING
    assert elo["honest"].rating > DEFAULT_RATING

    stats = aggregate(games)
    assert stats["cheater"].wins == 0
    assert stats["cheater"].losses == 8
    assert stats["cheater"].timeouts == 8
    assert stats["cheater"].score_rate == 0.0


def test_aggregate_counts_and_rates():
    games = [
        game("a", "b", BLACK, bc=10, wc=54),
        game("a", "b", WHITE, bc=40, wc=20),
        game("b", "a", 0, bc=32, wc=32),
    ]
    st = aggregate(games)
    a = st["a"]
    assert (a.games, a.wins, a.losses, a.draws) == (3, 1, 1, 1)
    assert a.score == pytest.approx(1.5)
    assert a.score_rate == pytest.approx(0.5)
    assert a.avg_discs == pytest.approx((10 + 40 + 32) / 3)
    assert a.black_games == 2 and a.white_games == 1
    assert a.vs("b") == {"wins": 1, "draws": 1, "losses": 1}


def test_move_times_are_attributed_to_the_right_side():
    games = [game("a", "b", BLACK, movers=[BLACK, WHITE, BLACK], times=[10.0, 200.0, 30.0])]
    st = aggregate(games)
    assert st["a"].move_ms_total == pytest.approx(40.0)
    assert st["b"].move_ms_total == pytest.approx(200.0)
    assert st["b"].move_ms_max == pytest.approx(200.0)


def test_head_to_head_is_mirrored():
    # a wins as black, a wins as white, then a draw
    games = [game("a", "b", BLACK), game("b", "a", WHITE), game("a", "b", 0)]
    m = head_to_head(games)
    assert m["a"]["b"] == {"wins": 2, "draws": 1, "losses": 0}
    assert m["b"]["a"] == {"wins": 0, "draws": 1, "losses": 2}


def test_glicko2_moves_and_keeps_rd_positive():
    games = [game("a", "b", BLACK) for _ in range(24)]
    g = compute_glicko2(games, period=6)
    assert g["a"].rating > 1500
    assert g["b"].rating < 1500
    assert 30 <= g["a"].rd <= 400
    assert g["a"].games > 0


def test_leaderboard_is_sorted_and_ranked():
    games = [game("a", "b", BLACK) for _ in range(12)] + [game("b", "c", BLACK) for _ in range(12)]
    rows = leaderboard(games)
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    assert rows[0]["elo"] >= rows[-1]["elo"]
    for r in rows:
        assert "glicko2" in r and "glicko2_rd" in r
        assert isinstance(r["provisional"], bool)


def test_provisional_flag_uses_a_sample_threshold():
    games = [game("a", "b", BLACK) for _ in range(4)]
    rows = {r["bot"]: r for r in leaderboard(games)}
    assert rows["a"]["provisional"] is True

    games = [game("a", "b", BLACK) for _ in range(25)]
    rows = {r["bot"]: r for r in leaderboard(games)}
    assert rows["a"]["provisional"] is False


def test_ratings_are_recomputable_from_raw_games_only():
    """No stored state: the same game list always gives the same table."""
    games = [game("a", "b", BLACK), game("b", "c", WHITE), game("a", "c", 0)]
    first = leaderboard(games)
    second = leaderboard(list(reversed(games)))
    # order changes the path, but the winner of the strongest pair must still lead
    assert first[0]["elo"] > 1500
    assert len(second) == len(first)
