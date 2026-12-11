# Community bots

Layout: `bots/community/<author>/<bot-id>/v<version>/`, each containing
`bot.json` plus the entry file.

```
bots/community/
  your-handle/
    my-bot/
      v1/
        bot.json
        bot.py
      v2/
        bot.json
        main.cpp
```

A version directory is **immutable** once it has played a game: its results
belong to that exact source. Change the code, add a new version directory.

Submissions arrive as pull requests; nothing here is executed automatically.
See `CONTRIBUTING.md` and `docs/SECURITY.md`.

To try a bot locally before submitting:

```bash
arena validate --bot bots/community/your-handle/my-bot/v1
arena register --bot ./my-bot          # from a scratch directory
arena benchmark --bot my-bot --against random,greedy-loser,positional
```
