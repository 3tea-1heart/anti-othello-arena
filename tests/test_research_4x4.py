from engine.core import BLACK, WHITE, Position
from scripts.research_experiments import WIN, _exact_4x4_value


def play_moves(moves):
    pos = Position.start(4)
    for move in moves:
        pos, _ = pos.play(move)
    return pos


def test_exact_opening_and_white_to_move_regression():
    assert _exact_4x4_value(Position.start(4))[0] == WIN + 3
    pos = play_moves([4, 8, 15, 0, 13])
    assert pos.to_move == WHITE
    assert pos.legal_moves() == [2, 7, 11, 14]
    assert _exact_4x4_value(pos)[0] == WIN + 6

    values = []
    for move in pos.legal_moves():
        child, _ = pos.play(move)
        value = _exact_4x4_value(child)[0]
        values.append(value if child.to_move == pos.to_move else -value)
    assert values == [-WIN - 2, -WIN - 4, 0, WIN + 6]


def test_explicit_pass_and_terminal_perspectives():
    pos = play_moves([4, 8, 15, 0, 13, 14, 12, 11, 7, 2, 1])
    assert pos.to_move == BLACK and pos.legal_moves() == [3]
    passed = Position(size=4, cells=pos.cells, to_move=WHITE)
    assert not passed.legal_moves()
    assert not passed.is_terminal()
    assert _exact_4x4_value(passed)[0] == WIN + 6
    end, _ = pos.play(3)
    assert end.counts() == (11, 5) and end.is_terminal()
    white = Position(size=4, cells=end.cells, to_move=WHITE)
    assert _exact_4x4_value(end)[0] == -WIN - 6
    assert _exact_4x4_value(white)[0] == WIN + 6
