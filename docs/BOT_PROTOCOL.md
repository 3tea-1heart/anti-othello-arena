# Bot Protocol v1

> **中文摘要**：机器人通过标准输入/输出使用 JSON Lines 与裁判通信，一局一个常驻进程。消息类型：`hello`、`init`、`ready`、`move`、`end`、`bye`。标准输出只用于协议，调试信息写标准错误。没有合法行动时不要伪造动作，裁判会自动跳过。裁判从不相信机器人报告的棋盘或胜负。

Transport: **JSON Lines over stdin/stdout**. One process per game, started once
and kept alive. Exactly one JSON object per line, UTF-8, no BOM.

```
referee                          bot
   |  -- hello ---------------->   |
   |  <--------------- hello ---   |
   |  -- init ----------------->   |
   |  <--------------- ready ---   |
   |  -- move ----------------->   |   (repeated)
   |  <--------------- move ----   |
   |  -- end ------------------>   |
   |  <--------------- bye -----   |
```

`stdout` carries protocol traffic only. Anything you print there that is not a
protocol object is a protocol violation. Use `stderr` for logs; the referee keeps
a capped tail for diagnostics.

## Messages from the referee

### `hello`

```json
{"type":"hello","protocol":1,"name":"my-bot","version":"1.0"}
```

Sent immediately after launch. The bot must answer with its own `hello` (or a
`ready`) carrying the same `protocol` number.

### `init`

```json
{
  "type":"init",
  "game_id":"a1b2c3",
  "you":1,
  "rules":{"id":"anti-8","name":"Anti-Othello 8x8","mode":"anti","size":8,
           "version":"1.0","time_per_move_ms":200,"time_total_ms":60000},
  "size":8,
  "budget":{"move_ms":200,"total_ms":60000},
  "seed":20260101,
  "opponent":"V6 Minimax",
  "protocol":1
}
```

`you` is `1` for black and `2` for white. `seed` is the game seed — use it if you
want reproducible randomness. Answer with `{"type":"ready"}`.

### `move`

```json
{
  "type":"move",
  "game_id":"a1b2c3",
  "rules":{"id":"anti-8","mode":"anti","size":8},
  "board":{"size":8,"rows":["........","........","........","...BW...","...WB...","........","........","........"]},
  "you":1,
  "to_move":1,
  "move_no":12,
  "legal_moves":[[2,3],[3,2],[5,4],[4,5]],
  "budget":{"move_ms":200,"total_ms":60000,"remaining_ms":58400},
  "objective":{"objective":"anti","visibility":"public","target":null},
  "history":[{"ply":0,"player":1,"row":2,"col":3,"flipped":[[2,2]],"ms":1.2}],
  "seed":20260101
}
```

- `board.rows` — top row first, `B` black, `W` white, `.` empty, `#` wall.
- `legal_moves` — `[row, col]` pairs, 0-based. Never empty: the referee passes
  for you instead of asking.
- `budget` — `move_ms` for this move, `total_ms` for the game, `remaining_ms`
  what is left of your clock.
- `objective` — what this game is scored on. In `hidden` mode you only see your
  own goal. In `switch` mode you also get the switch schedule.
- `history` — every move so far with the discs it flipped. You may ignore it.

### `end`

```json
{"type":"end","result":{"winner":1,"reason":"normal","black":14,"white":50,
                        "objective":"anti","moves":58}}
```

Sent after the game, including after a loss by violation. Answer with
`{"type":"bye"}` and exit, or just exit.

## Messages from the bot

| Message | Required | Notes |
|---|---|---|
| `{"type":"hello","protocol":1,"name":"…","version":"…"}` | yes | protocol must be `1` |
| `{"type":"ready"}` | yes, after `init` | |
| `{"type":"move","row":2,"col":3}` | yes, per move | canonical form |
| `{"type":"bye"}` | optional | after `end` |

`move` also tolerates two alternative shapes, so a formatting slip does not
waste a game:

```json
{"type":"move","move":[2,3]}
{"type":"move","index":19}
```

`index` is `row * size + col`. Prefer `row`/`col`.

## Rules the referee enforces

1. **One object per line.** A line over 64 KiB is a violation and the process is
   killed.
2. **Answer within the deadline.** The referee allows the move budget plus a
   small IPC grace. Exceeding it is a `timeout` violation.
3. **Only legal moves.** The referee re-checks against its own legal set. An
   illegal move is an `illegal` violation, even if it looks plausible.
4. **No invented moves when you have none.** If `legal_moves` is empty the
   referee does not send you a `move` message at all.
5. **No crashes.** A non-zero exit or a closed stdout mid-game is a `crash`
   violation.
6. **stdout is protocol-only.** Debug output goes to stderr.

Every violation is an immediate loss. There is no way to convert a violation
into a win, which is deliberate: in a game where losing wins, "fail on purpose"
must not pay.

## Trust model

The referee trusts **nothing** the bot says about the position, the clock, the
score or the result. It owns the board, recomputes legality, measures the clock
itself and derives the outcome from the final position plus its own violation
log. A bot cannot report a result.

## Timing

- The clock starts when the `move` message is written and stops when a valid
  reply is parsed.
- `remaining_ms` decreases by the measured wall time. Hitting zero is a
  `timeout`.
- For in-process official bots the referee applies a hard cap of
  `3 × move_ms + 250 ms`; exceeding it is also a `timeout`. Subprocess bots are
  killed at the deadline.

Compile time is **not** part of the match clock. Build before the tournament and
report the build separately.

## Versioning

`protocol` is an integer. This document describes version `1`. A bot that
reports a different number is rejected at handshake. Backwards-incompatible
changes bump the number; additive fields (new keys in `move`) do not.

## Minimal conforming transcript

```
→ {"type":"hello","protocol":1,"name":"x","version":"1.0"}
← {"type":"hello","protocol":1,"name":"x","version":"1.0"}
→ {"type":"init","you":1,"size":8,"budget":{"move_ms":200,"total_ms":60000},"seed":1}
← {"type":"ready"}
→ {"type":"move","legal_moves":[[2,3]],"board":{"size":8,"rows":["........",...]},"you":1}
← {"type":"move","row":2,"col":3}
→ {"type":"end","result":{"winner":1}}
← {"type":"bye"}
```

## Reference implementations

- Python: [`sdk/python/anti_othello_bot.py`](../sdk/python/anti_othello_bot.py)
- C++11, no dependencies: [`sdk/cpp/main.cpp`](../sdk/cpp/main.cpp)

Both are exercised by the test suite: `tests/test_protocol.py`,
`tests/test_sandbox.py` and `arena validate`.
