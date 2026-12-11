"""Differential test: bitboard engine vs reference engine.

Compares, for random positions and complete random games:
  * legal move sets
  * flip sets for every legal move
  * successor positions
  * terminal detection and disc counts
"""

from __future__ import annotations

import random

import pytest

from engine import bitboard as bb
from engine.core import BLACK, WHITE, Position


def random_position(rng: random.Random, plies: int) -> Position:
    pos = Position.start(8)
    for _ in range(plies):
        legal = pos.legal_moves()
        if not legal:
            break
        pos, _ = pos.play(rng.choice(legal))
    return pos


def test_initial_state_matches():
    p, o = bb.initial()
    pos = Position.start(8)
    rp, ro = bb.from_position(pos)
    assert (p, o) == (rp, ro)
    assert bb.moves(p, o) == sum(1 << m for m in pos.legal_moves())


@pytest.mark.parametrize("seed", range(40))
def test_random_positions_match(seed):
    rng = random.Random(seed)
    plies = rng.randint(0, 40)
    pos = random_position(rng, plies)
    bpos = bb.BBPosition.from_position(pos)

    ref_moves = sorted(pos.legal_moves())
    bit_moves = sorted(bpos.legal_moves())
    assert ref_moves == bit_moves, f"legal moves differ at plies={plies}"

    assert bpos.counts() == pos.counts()
    assert bpos.empty_count() == pos.empty_count()
    assert bpos.is_terminal() == (not ref_moves)

    for mv in ref_moves:
        ref_flips = sorted(pos.flips(mv))
        bit_flips = bb.flips(
            bpos.player, bpos.opp, 1 << mv
        )
        got = [i for i in range(64) if bit_flips >> i & 1]
        assert sorted(got) == ref_flips, f"flips differ for move {mv}"

        ref_next, _ = pos.play(mv)
        bit_next = bpos.play(mv)
        assert bit_next.to_position().to_key() == ref_next.to_key()


@pytest.mark.parametrize("seed", range(10))
def test_complete_games_match(seed):
    rng = random.Random(1000 + seed)
    pos = Position.start(8)
    bpos = bb.BBPosition.start()
    plies = 0
    while True:
        ref_moves = sorted(pos.legal_moves())
        assert ref_moves == sorted(bpos.legal_moves())
        if not ref_moves:
            break
        mv = rng.choice(ref_moves)
        pos, _ = pos.play(mv)
        bpos = bpos.play(mv)
        plies += 1
        assert plies <= 60
    assert bpos.to_position().to_key() == pos.to_key()
    assert bpos.counts() == pos.counts()
    assert bpos.is_terminal()


def test_flips_never_leave_opponent_bits_outside_board():
    rng = random.Random(99)
    pos = Position.start(8)
    for _ in range(60):
        legal = pos.legal_moves()
        if not legal:
            break
        mv = rng.choice(legal)
        p, o = bb.from_position(pos)
        if pos.to_move == WHITE:
            p, o = o, p
        f = bb.flips(p, o, 1 << mv)
        assert f & ~bb.FULL == 0
        assert f & p == 0
        pos, _ = pos.play(mv)
