# Contributing

Thanks for looking. This project has two kinds of contribution and they have
different rules.

## 1. Platform code

Engine, arena, frontend, backend, SDKs, docs.

Before opening a pull request:

```bash
python -m pip install -e ".[dev]"
python -m pytest                       # 167 tests
python -m arena.cli selftest

cd frontend
npm ci
npx tsc --noEmit
npm test                               # cross-language parity
npm run build
```

If you touch the engine or a browser bot, regenerate the parity fixtures:

```bash
python scripts/gen_web_fixtures.py
cd frontend && npm test
```

If you touch the engine, the bitboard differential test must still pass. If you
touch the rules, add a test that pins the new behaviour and update
`docs/RULES.md`.

Style: no formatter religion. Match the surrounding code, keep functions small,
prefer a clear name over a comment. Type hints on public functions. No new
runtime dependency without a reason in the pull request description.

## 2. A bot

Bots live in `bots/community/<author>/<bot-id>/v<version>/`.

```
bots/community/your-handle/my-bot/v1/
  bot.json
  bot.py            (or main.cpp + a build note)
```

Requirements:

- `bot.json` passes `arena validate --bot <dir>`
- the bot plays legally against every official bot at least once
- it does not read files outside its working directory
- it does not open network connections
- it does not attempt to detect or exploit the referee
- the source licence is declared and is compatible with the repository (MIT,
  Apache-2.0, BSD, or a public-domain dedication)

What happens after you open the pull request:

1. **Review.** A human reads the code. Nothing is executed automatically.
2. **Local evaluation.** After source review, an operator runs
   `arena validate --bot <dir> --allow-untrusted`, then a local benchmark
   against the reference bots. Local process limits are not a security boundary.
3. **Scheduling.** If it is not broken or abusive, it enters a tournament and
   appears on the ladder with a provisional flag until it has 20 games.
4. **Versioning.** Your bot's version is immutable once it has played. A new
   version is a new directory, with its own record.

You keep the copyright. Submitting grants the project a non-exclusive licence to
execute, evaluate, archive and publish results for that bot.

## What will be rejected

- code that tries to break out of the sandbox, read other bots' data, or write
  outside its directory
- code that tries to fake a result, a clock reading or a board state
- code that deliberately triggers a violation to manipulate rating
  (a violation is a loss, so this does not even work — but it is also not welcome)
- renamed copies of an existing bot presented as a new strategy
- a version bump with no behavioural change

## Reporting a bug

Include: what you ran, what you expected, what happened, and the smallest
reproduction. If it involves a game, attach the game id (`arena stats` or the
replay JSON) so the record can be replayed.

## Adding a ruleset

1. Add it to `default_rulesets()` in `engine/rules.py` with a new `id`.
2. Add a test in `tests/test_engine.py` covering the outcome.
3. Document it in `docs/RULES.md` under "Modes and ladders".
4. Run a small tournament so the ladder is not empty.

Different board sizes and rule versions must never share a ladder.

## Adding an official bot

It needs to be a genuinely different mechanism, not a depth knob. Write it, add
`bot.json` with honest `strengths` and `weaknesses`, run it through a round-robin
with the existing bots, and put the result in the pull request description. If
it does not beat the bot it claims to replace, say so.

## Commit messages

Short imperative subject, then a body that says *why*. If the change alters a
published number (rating, benchmark, champion), mention the before and after.

## Code of conduct

Be direct about code, generous about people. Disagreement about a strategy is
the point of the project; contempt is not.
