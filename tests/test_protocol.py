"""Protocol tests: encoding, tolerant parsing, and hard limits."""

from __future__ import annotations

import json

import pytest

from arena import protocol as p
from engine.core import BLACK, WHITE, Position


def test_hello_roundtrip():
    msg = p.hello_message("bot-x", "2.1", bot_id="x")
    decoded = p.decode(p.encode(msg))
    assert decoded["type"] == "hello"
    assert decoded["protocol"] == p.PROTOCOL_VERSION
    assert decoded["name"] == "bot-x"


def test_decode_rejects_garbage():
    with pytest.raises(p.ProtocolError):
        p.decode("")
    with pytest.raises(p.ProtocolError):
        p.decode("not json")
    with pytest.raises(p.ProtocolError):
        p.decode("[1,2,3]")
    with pytest.raises(p.ProtocolError):
        p.decode('{"row":1}')


def test_decode_rejects_oversized_line():
    huge = json.dumps({"type": "move", "blob": "x" * (p.MAX_LINE_BYTES + 10)})
    with pytest.raises(p.ProtocolError):
        p.decode(huge)


@pytest.mark.parametrize(
    "msg,expected",
    [
        ({"type": "move", "row": 2, "col": 3}, (2, 3)),
        ({"type": "move", "move": [4, 5]}, (4, 5)),
        ({"type": "move", "move": (1, 0)}, (1, 0)),
        ({"type": "move", "index": 27}, (3, 3)),
        ({"type": "move", "row": "2", "col": "3"}, (2, 3)),
    ],
)
def test_parse_move_accepts_documented_forms(msg, expected):
    assert p.parse_move(msg, 8) == expected


@pytest.mark.parametrize(
    "msg",
    [
        {"type": "move"},
        {"type": "move", "row": 1},
        {"type": "move", "move": [1]},
        {"type": "move", "move": "d3"},
        {"type": "move", "index": 999},
        {"type": "move", "row": "x", "col": 1},
    ],
)
def test_parse_move_rejects_bad_shapes(msg):
    with pytest.raises(p.ProtocolError):
        p.parse_move(msg, 8)


def test_board_rows_use_protocol_symbols():
    pos = Position.start(8)
    rows = p.board_rows(pos.cells, 8)
    assert len(rows) == 8
    assert all(len(r) == 8 for r in rows)
    assert rows[3][3] == "W" and rows[3][4] == "B"


def test_state_payload_is_json_serialisable_and_complete():
    pos = Position.start(8)
    legal = [(m // 8, m % 8) for m in pos.legal_moves()]
    payload = p.state_payload(
        game_id="g1",
        rules={"id": "anti-8", "mode": "anti", "size": 8},
        size=8,
        cells=pos.cells,
        you=BLACK,
        to_move=BLACK,
        move_no=0,
        legal=legal,
        budget_move_ms=1000,
        budget_total_ms=60000,
        remaining_ms=60000,
        objective={"objective": "anti"},
        history=[],
        seed=42,
    )
    text = p.encode(payload)
    back = p.decode(text)
    for key in ("game_id", "rules", "board", "you", "to_move", "move_no",
                "legal_moves", "budget", "objective", "history", "seed"):
        assert key in back
    assert len(back["legal_moves"]) == 4
    assert back["board"]["rows"][3][3] == "W"


def test_move_message_shape():
    msg = p.move_message(1, 2)
    assert msg == {"type": "move", "row": 1, "col": 2}
    assert json.loads(p.encode(msg))["row"] == 1
