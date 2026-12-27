"""Independently verify every study against the archived game and Python referee."""
import json
from pathlib import Path

import pytest

from engine.core import BLACK, Position, replay_moves

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
STUDIES = json.loads((FRONTEND / "src/studies.json").read_text(encoding="utf-8"))


def margin(pos: Position, player: int) -> int:
    if pos.is_terminal():
        black, white = pos.counts()
        return white - black if player == BLACK else black - white
    choose = max if pos.to_move == player else min
    return choose(margin(pos.play(move)[0], player) for move in pos.legal_moves())


@pytest.mark.parametrize("study", STUDIES, ids=lambda s: s["id"])
def test_archived_ending(study):
    path = FRONTEND / "public/data/replays" / (study["id"] + ".json")
    game = json.loads(path.read_text(encoding="utf-8"))
    assert game["rules_id"] == "anti-8"
    ply = study["ply"]
    states = replay_moves(Position.from_key(game["initial_key"]), game["moves"])
    root = states[ply]
    assert root.to_key() == study["key"]
    assert root.empty_count() <= 6
    assert game["moves"][ply] == study["played"]
    assert states[-1].counts() == (game["black_count"], game["white_count"])
    assert study["scores"] == {
        str(move): margin(root.play(move)[0], root.to_move)
        for move in root.legal_moves()
    }
