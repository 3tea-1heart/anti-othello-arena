"""Exercise only a self-authored bot and the project's official bots."""
import json
from pathlib import Path
import shutil
import subprocess
import sys


def test_reviewed_python_entrant_from_a_clean_checkout(tmp_path):
    source = Path(__file__).resolve().parents[1]
    repo = tmp_path / "repo"
    for directory in ("engine", "arena", "sdk", "bots/official"):
        shutil.copytree(source / directory, repo / directory,
                        ignore=shutil.ignore_patterns("__pycache__"))
    bot = tmp_path / "starter with spaces"
    bot.mkdir()
    shutil.copyfile(source / "sdk/python/anti_othello_bot.py", bot / "anti_othello_bot.py")
    (bot / "bot.json").write_text(json.dumps({
        "id": "local-starter", "name": "Local Starter", "author": "local-test",
        "version": "1.0", "language": "python", "entry": "bot.py",
        "official": False, "ranked": False, "training_allowed": False,
    }), encoding="utf-8")
    (bot / "bot.py").write_text(
        "from anti_othello_bot import run, flips\n"
        "def choose(state):\n"
        "    if state.move_no == 0 and state.counts() != (2, 2):\n"
        "        raise SystemExit('opening board is inconsistent')\n"
        "    return state.legal[0]\n"
        "def init(msg):\n"
        "    assert msg['size'] == 8\n"
        "if __name__ == '__main__':\n"
        "    run(choose, on_init=init)\n", encoding="utf-8")

    def cli(*args, check=True):
        return subprocess.run(
            [sys.executable, "-m", "arena.cli", "--db", str(tmp_path / "matches.db"), *args],
            cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=25, check=check,
        )

    assert "protocol: skipped" in cli("validate", "--bot", str(bot)).stdout
    assert "protocol: ok" in cli("validate", "--bot", str(bot), "--allow-untrusted").stdout
    cli("register", "--bot", str(bot))
    bench = ("benchmark", "--bot", "local-starter", "--against", "random", "--openings", "0")
    assert cli(*bench, check=False).returncode != 0
    for black, white in [("local-starter", "random"), ("random", "local-starter")]:
        assert "reason=normal" in cli("play", "--black", black, "--white", white,
                                      "--allow-untrusted").stdout
    first = cli(*bench, "--allow-untrusted").stdout
    assert '"played": 2' in first and '"violations": 0' in first
    assert "Local Starter: 2 games" in first
    cli(*bench, "--seed", "2", "--allow-untrusted")
    replay = cli(*bench, "--allow-untrusted").stdout
    assert '"skipped_existing": 2' in replay and "Local Starter: 2 games" in replay
    official = cli("benchmark", "--bot", "greedy-loser", "--against", "random",
                   "--openings", "0").stdout
    assert "V1 Greedy Loser: 2 games" in official
