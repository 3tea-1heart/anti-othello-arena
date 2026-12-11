"""Referee tests: the referee must never trust a bot, and a violation is always
a loss regardless of the disc count."""

from __future__ import annotations

import pytest

from arena.botapi import BotBase, BotState, Violation
from arena.runner import InProcessPlayer, MatchConfig, Player, play_game
from engine.core import BLACK, WHITE, Position
from engine.rules import RuleSet, default_rulesets

RULES = RuleSet(id="anti-8", name="anti", mode="anti", size=8,
                time_per_move_ms=200, time_total_ms=8000)


def mk(bot: BotBase, name: str = "bot") -> InProcessPlayer:
    return InProcessPlayer(bot, name, "1.0")


class AlwaysFirst(BotBase):
    def choose(self, state: BotState) -> int:
        return state.legal[0]


class AlwaysIllegal(BotBase):
    def choose(self, state: BotState) -> int:
        occupied = [i for i, v in enumerate(state.position.cells) if v != 0]
        return occupied[0]


class OffBoard(BotBase):
    def choose(self, state: BotState) -> int:
        return 9999


class Explodes(BotBase):
    def choose(self, state: BotState) -> int:
        raise RuntimeError("deliberate")


class Sleeps(BotBase):
    def choose(self, state: BotState) -> int:
        import time

        time.sleep(1.2)   # budget is 200 ms, hard cap 3x + 250 ms
        return state.legal[0]


class SlowButLegal(BotBase):
    """Returns a legal move after the budget, relying on the hard cap."""

    def choose(self, state: BotState) -> int:
        import time

        time.sleep(0.05)
        return state.legal[0]


def test_normal_game_produces_a_complete_record():
    rec, diag = play_game(mk(AlwaysFirst(), "a"), mk(AlwaysFirst(), "b"),
                          MatchConfig(rules=RULES, seed=3))
    assert rec.reason == "normal"
    assert len(rec.moves) == len(rec.movers) == len(rec.times_ms)
    assert rec.black_count + rec.white_count + Position.from_key(rec.final_key).empty_count() == 64
    assert rec.winner in (0, 1, 2)
    assert rec.engine_version
    assert rec.initial_key.startswith("8/1/0/0/")
    # replay must reproduce the final position
    from engine.core import replay_moves

    states = replay_moves(Position.from_key(rec.initial_key), rec.moves)
    assert states[-1].to_key() == rec.final_key


def test_illegal_move_loses_immediately():
    rec, diag = play_game(mk(AlwaysIllegal(), "cheat"), mk(AlwaysFirst(), "honest"),
                          MatchConfig(rules=RULES, seed=1))
    assert rec.reason == "illegal"
    assert rec.winner == WHITE           # black violated
    assert "illegal" in rec.violations
    assert "not in legal set" in diag["violation_detail"]


def test_off_board_move_is_illegal():
    rec, _ = play_game(mk(OffBoard(), "oob"), mk(AlwaysFirst(), "ok"),
                       MatchConfig(rules=RULES, seed=1))
    assert rec.reason == "illegal"
    assert rec.winner == WHITE


def test_crash_loses_even_when_the_board_would_favour_the_offender():
    # A crash must not be a route to a low disc count.
    rec, diag = play_game(mk(AlwaysFirst(), "ok"), mk(Explodes(), "boom"),
                          MatchConfig(rules=RULES, seed=2))
    assert rec.reason == "crash"
    assert rec.winner == BLACK
    assert "RuntimeError" in diag["violation_detail"]


def test_timeout_is_detected_by_the_hard_cap():
    rec, diag = play_game(mk(Sleeps(), "slow"), mk(AlwaysFirst(), "ok"),
                          MatchConfig(rules=RULES, seed=1))
    assert rec.reason == "timeout"
    assert rec.winner == WHITE
    assert "hard cap" in diag["violation_detail"]


def test_fast_bot_is_not_flagged():
    rec, _ = play_game(mk(SlowButLegal(), "quick"), mk(AlwaysFirst(), "ok"),
                       MatchConfig(rules=RULES, seed=5))
    assert rec.reason == "normal"


def test_pass_is_handled_by_the_referee_not_the_bot():
    """A position where the opponent must pass: the referee keeps the turn."""
    from engine.core import Position as P

    rows = [
        "........",
        "........",
        "........",
        "..BW....",
        "........",
        "........",
        "........",
        "........",
    ]
    cells = []
    sym = {".": 0, "B": 1, "W": 2}
    for row in rows:
        cells.extend(sym[c] for c in row)
    opening = P(size=8, cells=bytes(cells), to_move=BLACK)
    rec, _ = play_game(mk(AlwaysFirst(), "a"), mk(AlwaysFirst(), "b"),
                       MatchConfig(rules=RULES, seed=1, opening=opening))
    assert rec.reason == "normal"
    # after black's move white has no discs, so black moves again
    assert rec.movers[0] == BLACK
    if len(rec.movers) > 1:
        assert rec.movers[1] == BLACK


def test_game_record_never_exceeds_board_capacity():
    rec, _ = play_game(mk(AlwaysFirst(), "a"), mk(AlwaysFirst(), "b"),
                       MatchConfig(rules=RULES, seed=9))
    assert len(rec.moves) <= 60
    assert rec.black_count + rec.white_count <= 64


@pytest.mark.parametrize("rules_id", ["anti-4", "anti-6", "anti-8"])
def test_all_board_sizes_play_to_a_terminal_position(rules_id):
    rules = next(r for r in default_rulesets() if r.id == rules_id)
    rules = RuleSet.from_dict({**rules.to_dict(), "time_per_move_ms": 100})
    rec, _ = play_game(mk(AlwaysFirst(), "a"), mk(AlwaysFirst(), "b"),
                       MatchConfig(rules=rules, seed=4))
    final = Position.from_key(rec.final_key)
    assert final.is_terminal()
    assert rec.reason == "normal"


def test_standard_mode_objective_is_reported():
    rules = RuleSet(id="standard-8", name="std", mode="standard", size=8,
                    time_per_move_ms=100, time_total_ms=8000)
    rec, _ = play_game(mk(AlwaysFirst(), "a"), mk(AlwaysFirst(), "b"),
                       MatchConfig(rules=rules, seed=1))
    assert rec.reason == "normal"
    if rec.winner:
        assert (rec.winner == BLACK) == (rec.black_count > rec.white_count)


def test_scripted_violation_player_interface():
    class Bad(Player):
        name = "bad"
        version = "0"

        def start(self, ctx):
            raise Violation("crash", "cannot start")

        def choose(self, state):  # pragma: no cover - never reached
            raise AssertionError

        def finish(self, result): ...

        def close(self): ...

    rec, diag = play_game(Bad(), mk(AlwaysFirst(), "ok"), MatchConfig(rules=RULES, seed=1))
    assert rec.reason == "crash"
    assert rec.winner == WHITE
    assert "start" in diag["violation_detail"]
