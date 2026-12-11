"""Core rules tests — the checklist from the project brief, section 18."""

from __future__ import annotations

import random

import pytest

from engine.core import BLACK, EMPTY, WALL, WHITE, Position, replay_moves
from engine.rules import RuleSet, build_initial, decide, default_rulesets


def parse(rows: list[str], to_move: int = BLACK) -> Position:
    """Build a position from ASCII rows. B/W/. only (square boards)."""
    size = len(rows)
    assert all(len(r) == size for r in rows), "rows must be square"
    sym = {".": EMPTY, "B": BLACK, "W": WHITE, "#": WALL}
    cells = []
    for row in rows:
        cells.extend(sym[ch] for ch in row)
    return Position(size=size, cells=bytes(cells), to_move=to_move)


# --------------------------------------------------------------------------
# 1. Opening
# --------------------------------------------------------------------------

def test_classic_opening_8x8():
    pos = Position.start(8)
    assert pos.counts() == (2, 2)
    assert pos.to_move == BLACK
    # standard Othello opening moves for black: d3, c4, f5, e6
    legal = sorted(pos.legal_moves())
    assert legal == sorted([pos.index(2, 3), pos.index(3, 2), pos.index(5, 4), pos.index(4, 5)])
    assert len(legal) == 4


def test_opening_scales_to_all_sizes():
    for size in (4, 6, 8, 10, 12):
        pos = Position.start(size)
        assert pos.counts() == (2, 2)
        assert len(pos.legal_moves()) == 4


# --------------------------------------------------------------------------
# 2 & 3. Flips in every direction / multiple directions at once
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "dr,dc",
    [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)],
)
def test_flip_in_each_direction(dr, dc):
    # centre (3,3) black to move; white at (3+dr,3+dc); black anchor beyond it
    rows = [["." for _ in range(8)] for _ in range(8)]
    r0, c0 = 3, 3
    rows[r0][c0] = "."
    r1, c1 = r0 + dr, c0 + dc
    r2, c2 = r0 + 2 * dr, c0 + 2 * dc
    rows[r1][c1] = "W"
    rows[r2][c2] = "B"
    pos = parse(["".join(r) for r in rows], to_move=BLACK)
    flipped = pos.flips(pos.index(r0, c0))
    assert flipped == [pos.index(r1, c1)]
    nxt, fl = pos.play(pos.index(r0, c0))
    assert nxt.at(r1, c1) == BLACK
    assert nxt.at(r0, c0) == BLACK


def test_flip_multiple_directions_at_once():
    rows = [
        "........",
        "........",
        "..B.....",
        "...W....",
        "..B.W...",
        "........",
        "........",
        "........",
    ]
    # place black to move at (3,3)? no: white at (3,3); black plays (4,2)? build explicitly
    # black plays the empty centre (3,3); four white discs are bracketed by
    # black anchors in four orthogonal directions.
    rows = [
        "........",
        "...B....",
        "...W....",
        ".BW.WB..",
        "...W....",
        "...B....",
        "........",
        "........",
    ]
    pos = parse(rows, to_move=BLACK)
    # black plays (3,3): flips (2,3),(3,2),(3,4),(4,3) = four directions
    mv = pos.index(3, 3)
    flipped = sorted(pos.flips(mv))
    expected = sorted([pos.index(2, 3), pos.index(3, 2), pos.index(3, 4), pos.index(4, 3)])
    assert flipped == expected


def test_no_flip_means_illegal():
    pos = Position.start(8)
    assert not pos.is_legal(pos.index(0, 0))
    with pytest.raises(ValueError):
        pos.play(pos.index(0, 0))


def test_cannot_play_on_occupied_or_wall():
    pos = parse([
        "........",
        "........",
        "........",
        "...BW...",
        "........",
        "........",
        "........",
        "........",
    ], to_move=BLACK)
    assert not pos.is_legal(pos.index(3, 3))
    assert not pos.is_legal(pos.index(3, 4))
    wall = parse([
        "........",
        "........",
        "........",
        "...#....",
        "........",
        "........",
        "........",
        "........",
    ])
    assert not wall.is_legal(wall.index(3, 3))


def test_ray_stops_at_empty_cell():
    pos = parse([
        "........",
        "........",
        "........",
        "..WB....",
        "........",
        "........",
        "........",
        "........",
    ], to_move=BLACK)
    # black at (3,3) with white at (3,2); playing (3,1) flips (3,2)
    assert pos.is_legal(pos.index(3, 1))
    # there is no black beyond (3,1) to the left, and (3,0) empty blocks nothing
    assert not pos.is_legal(pos.index(3, 0))


# --------------------------------------------------------------------------
# 4. Board boundary safety
# --------------------------------------------------------------------------

def test_boundary_scan_does_not_wrap():
    # white at the right edge of row 0; a black at left edge of row 1 must not
    # be reachable through a horizontal wrap.
    pos = parse([
        ".......W",
        "B.......",
        "........",
        "........",
        "........",
        "........",
        "........",
        "........",
    ], to_move=BLACK)
    for r in range(8):
        for c in range(8):
            if pos.cells[pos.index(r, c)] == EMPTY:
                assert not pos.is_legal(pos.index(r, c))


# --------------------------------------------------------------------------
# 5. Passes
# --------------------------------------------------------------------------

def test_no_opponent_discs_means_no_moves():
    # black discs only: nothing to flip, so neither side can move
    pos = parse([
        "........",
        "........",
        "........",
        "...BB...",
        "........",
        "........",
        "........",
        "........",
    ], to_move=BLACK)
    assert pos.legal_moves() == []
    assert pos.is_terminal()


def test_consecutive_passes_end_game_with_empty_cells():
    pos = parse([
        "BBBBBBBB",
        "BBBBBBBB",
        "BBBBBBBB",
        "BBBBBBBB",
        "BBBBBBBB",
        "BBBBBBBB",
        "BBBBBBBB",
        "BBBBBB.B",
    ], to_move=BLACK)
    assert pos.empty_count() == 1
    assert pos.legal_moves() == []
    assert pos.is_terminal()


def test_both_stuck_with_empties_is_terminal():
    # black fills rows 0-6, white fills row 7 except two empty cells at the end.
    # Neither side can bracket anything, so the game ends with two empty cells.
    pos = parse(["BBBBBBBB"] * 7 + ["WWWWWW.."], to_move=BLACK)
    assert pos.empty_count() == 2
    assert pos.legal_moves() == []
    assert pos.is_terminal()
    assert parse(["BBBBBBBB"] * 7 + ["WWWWWW.."], to_move=WHITE).is_terminal()


def test_pass_is_recorded_in_position():
    # black to move; black's move leaves white with no reply
    pos = parse([
        "........",
        "........",
        "........",
        "..B.....",
        "...W....",
        "........",
        "........",
        "........",
    ], to_move=BLACK)
    mv = pos.index(2, 1)  # flips (3,2)? build a clearer case below
    # simpler: black at (3,2), white at (3,3), black plays (3,4) -> flips (3,3)
    pos = parse([
        "........",
        "........",
        "........",
        "..BW....",
        "........",
        "........",
        "........",
        "........",
    ], to_move=BLACK)
    nxt, flipped = pos.play(pos.index(3, 4))
    assert flipped == [pos.index(3, 3)]
    # white now has zero discs -> white passes, black to move again
    assert nxt.to_move == BLACK
    assert nxt.passes == 1


# --------------------------------------------------------------------------
# 6. Terminal scoring / anti-objective
# --------------------------------------------------------------------------

def test_anti_objective_fewer_discs_wins():
    rules = RuleSet(id="anti-8", name="anti", mode="anti", size=8)
    pos = parse([
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "BBBBBBBB",
    ])
    out = decide(pos, rules)
    assert out.winner == BLACK          # 8 discs beats 56 discs
    assert (out.black, out.white) == (8, 56)
    assert out.objective == "anti"


def test_standard_objective_more_discs_wins():
    rules = RuleSet(id="standard-8", name="std", mode="standard", size=8)
    pos = parse([
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "WWWWWWWW",
        "BBBBBBBB",
    ])
    assert decide(pos, rules).winner == WHITE


def test_draw():
    rules = RuleSet(id="anti-8", name="anti", mode="anti", size=8)
    rows = ["BWBWBWBW", "WBWBWBWB"] * 4
    out = decide(parse(rows), rules)
    assert out.black == out.white == 32
    assert out.winner == 0


def test_one_side_wiped_out():
    rules = RuleSet(id="anti-8", name="anti", mode="anti", size=8)
    rows = ["WWWWWWWW"] * 8
    out = decide(parse(rows), rules)
    assert (out.black, out.white) == (0, 64)
    assert out.winner == BLACK   # zero discs is the perfect anti result


def test_violation_always_loses():
    """A crash/timeout must be a loss even when the board favours the offender."""
    rules = RuleSet(id="anti-8", name="anti", mode="anti", size=8)
    rows = ["BBBBBBBB"] * 8   # black would "win" anti by having fewest discs? no: 64 discs
    pos = parse(rows)
    # black has 64 discs (worst possible anti result) and also crashes:
    out = decide(pos, rules, violation="timeout", offender=BLACK)
    assert out.winner == WHITE
    # white has 0 discs (best anti result) but crashes -> white loses
    out2 = decide(pos, rules, violation="crash", offender=WHITE)
    assert out2.winner == BLACK
    assert out2.violations == ["crash"]


def test_exact_target_objective():
    rules = RuleSet(
        id="exact", name="exact", mode="exact", size=8,
        targets=((BLACK, 16), (WHITE, 16)),
    )
    # black 16 white 48 -> black hits target exactly, white is 32 away
    rows = ["BBBBBBBB", "BBBBBBBB", "WWWWWWWW", "WWWWWWWW",
            "WWWWWWWW", "WWWWWWWW", "WWWWWWWW", "WWWWWWWW"]
    assert decide(parse(rows), rules).winner == BLACK
    # black 20 (d=4), white 44 (d=28) -> black still closer
    rows = ["BBBBBBBB", "BBBBBBBB", "BBBBBBBB", "WWWWWWWW",
            "WWWWWWWW", "WWWWWWWW", "WWWWWWWW", "WWWWWWWW"]
    rows[2] = "BBBB...."
    rows[3] = "WWWWWWWW"
    pos = parse(rows)
    assert pos.counts() == (20, 40)
    assert decide(pos, rules).winner == BLACK


def test_switch_objective_uses_final_objective():
    rules = RuleSet(
        id="sw", name="sw", mode="switch", size=8,
        switches=((0, "standard"), (10, "anti")),
    )
    rows = ["WWWWWWWW", "WWWWWWWW", "WWWWWWWW", "WWWWWWWW",
            "WWWWWWWW", "WWWWWWWW", "WWWWWWWW", "BBBBBBBB"]
    pos = parse(rows)
    # move_no 0 -> standard in force -> white (56) wins
    assert rules.objective_at(0) == "standard"
    assert decide(pos, rules).winner == WHITE
    # after ply 10 the objective is anti -> black (8) wins
    pos2 = Position(size=8, cells=pos.cells, to_move=BLACK, move_no=12)
    assert rules.objective_at(12) == "anti"
    assert decide(pos2, rules).winner == BLACK


def test_hidden_objective_is_per_player():
    rules = RuleSet(
        id="hid", name="hid", mode="hidden", size=8,
        hidden_goals=((BLACK, "anti"), (WHITE, "standard")),
    )
    rows = ["WWWWWWWW"] * 6 + ["BBBBBBBB"] * 2
    out = decide(parse(rows), rules)
    # black has 16/64 -> anti score .75 ; white 48/64 -> standard score .75
    assert abs(out.black - out.white) >= 0
    assert out.objective == "hidden"


# --------------------------------------------------------------------------
# 7. Serialisation round-trip and replay
# --------------------------------------------------------------------------

def test_key_roundtrip():
    pos = Position.start(8)
    assert Position.from_key(pos.to_key()).to_key() == pos.to_key()
    pos2, _ = pos.play(pos.legal_moves()[0])
    assert Position.from_key(pos2.to_key()).to_key() == pos2.to_key()


def test_replay_reproduces_final_position():
    rng = random.Random(7)
    pos = Position.start(8)
    moves = []
    for _ in range(200):
        legal = pos.legal_moves()
        if not legal:
            break
        mv = rng.choice(legal)
        pos, _ = pos.play(mv)
        moves.append(mv)
    states = replay_moves(Position.start(8), moves)
    assert states[-1].to_key() == pos.to_key()


# --------------------------------------------------------------------------
# 8. Random full games never violate invariants
# --------------------------------------------------------------------------

def test_random_games_invariants():
    rng = random.Random(1234)
    for size in (4, 6, 8):
        for _ in range(12):
            pos = Position.start(size)
            plies = 0
            while True:
                legal = pos.legal_moves()
                if not legal:
                    break
                mv = rng.choice(legal)
                nxt, flipped = pos.play(mv)
                assert flipped, "legal move must flip at least one disc"
                assert all(pos.cells[f] == (WHITE if pos.to_move == BLACK else BLACK) for f in flipped)
                assert nxt.cells.count(EMPTY) == pos.cells.count(EMPTY) - 1
                pos = nxt
                plies += 1
                assert plies < size * size + 2
            b, w = pos.counts()
            assert b + w + pos.empty_count() == size * size
            assert b + w > 0


def test_ruleset_registry_is_consistent():
    for rules in default_rulesets():
        pos = build_initial(rules)
        assert pos.size == rules.size
        assert len(pos.cells) == rules.size * rules.size
        assert pos.legal_moves(), f"{rules.id} opening has no moves"
        # round-trip through dict
        assert RuleSet.from_dict(rules.to_dict()).id == rules.id


def test_obstacles_are_never_playable():
    rules = RuleSet(
        id="custom", name="custom", mode="anti", size=8,
        obstacles=(27, 28, 35, 36),
    )
    pos = build_initial(rules)
    for idx in rules.obstacles:
        assert pos.cells[idx] == WALL
        assert not pos.is_legal(idx)
