"""``arena`` command line interface.

Examples
--------
    arena list-bots
    arena play --black random --white minimax --verbose
    arena tournament --bots all --format round-robin --workers 4
    arena benchmark --bot hybrid
    arena export
    arena train --generations 12 --population 16
    arena validate --bot bots/community/me/my-bot
    arena db-check
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.core import BLACK, WHITE, Position  # noqa: E402
from engine.rules import default_rulesets  # noqa: E402
from engine import ENGINE_VERSION  # noqa: E402

from .db import Database  # noqa: E402
from .registry import Registry, get_registry  # noqa: E402


def _utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


def _rules(rules_id: str, move_ms: int | None = None, total_ms: int | None = None):
    for r in default_rulesets():
        if r.id == rules_id:
            break
    else:
        raise SystemExit(f"unknown ruleset '{rules_id}'. Known: "
                         + ", ".join(r.id for r in default_rulesets()))
    if move_ms or total_ms:
        r = replace(r, time_per_move_ms=move_ms or r.time_per_move_ms,
                    time_total_ms=total_ms or r.time_total_ms)
    return r


def _player(bot_id: str, allow_untrusted: bool, isolation: str):
    from .runner import InProcessPlayer, SubprocessPlayer
    from .sandbox import get_backend

    reg = get_registry()
    spec = reg.get(bot_id)
    if spec.language == "python" and spec.official:
        return InProcessPlayer(reg.load_instance(bot_id), spec.name, spec.version)
    if not spec.official and not allow_untrusted:
        raise SystemExit(
            f"'{bot_id}' is community code. Review it first, then pass --allow-untrusted "
            f"or --isolation docker."
        )
    return SubprocessPlayer(spec, backend=get_backend(isolation))


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def cmd_list_bots(args: argparse.Namespace) -> int:
    reg = get_registry(reload=True)
    print(f"{len(reg)} bots\n")
    print(f"{'id':22s} {'name':22s} {'ver':8s} {'lang':8s} {'family':12s} sizes")
    print("-" * 92)
    for spec in reg:
        print(f"{spec.id:22s} {spec.name:22s} {spec.version:8s} {spec.language:8s} "
              f"{spec.strategy_family:12s} {','.join(map(str, spec.sizes))}")
    if reg.errors:
        print("\nregistry warnings:")
        for e in reg.errors:
            print("  !", e)
    return 0


def cmd_play(args: argparse.Namespace) -> int:
    from .runner import MatchConfig, play_game

    rules = _rules(args.rules, args.time, args.total_time)
    opening = None
    if args.opening_seed is not None:
        from engine.openings import generate_opening

        opening = generate_opening(rules.size, args.opening_plies, args.opening_seed)
    black = _player(args.black, args.allow_untrusted, args.isolation)
    white = _player(args.white, args.allow_untrusted, args.isolation)

    t0 = time.perf_counter()
    record, diag = play_game(black, white, MatchConfig(rules=rules, seed=args.seed, opening=opening))
    dt = time.perf_counter() - t0

    if args.verbose:
        from engine.core import replay_moves

        states = replay_moves(Position.from_key(record.initial_key), record.moves)
        for i, st in enumerate(states):
            print(f"\n--- ply {i} ---")
            print(st)
    print(f"\n{record.black_bot} (B) {record.black_count} : {record.white_count} (W) {record.white_bot}")
    verdict = {0: "draw", 1: f"{record.black_bot} wins", 2: f"{record.white_bot} wins"}[record.winner]
    print(f"result: {verdict}  reason={record.reason}  plies={len(record.moves)}  {dt:.2f}s")
    if record.violations:
        print("violations:", record.violations, diag.get("violation_detail"))
    if args.save:
        from .runner import save_record

        path = save_record(record, args.save)
        print("saved", path)
    return 0


def cmd_tournament(args: argparse.Namespace) -> int:
    from .tournament import TournamentSpec, build_jobs, run_jobs

    reg = get_registry(reload=True)
    if args.bots in ("all", None):
        bots = [s.id for s in reg if s.supports(_rules(args.rules).size, _rules(args.rules).mode)]
    else:
        bots = [b.strip() for b in args.bots.split(",") if b.strip()]
    for b in bots:
        if b not in reg:
            raise SystemExit(f"unknown bot '{b}'")

    spec = TournamentSpec(
        name=args.name or f"{args.format} {args.rules}",
        rules_id=args.rules,
        bots=bots,
        format=args.format,
        opening_count=args.openings,
        opening_plies=args.opening_plies,
        time_per_move_ms=args.time,
        seed=args.seed,
        workers=args.workers,
        allow_untrusted=args.allow_untrusted,
        phase=args.phase,
        max_games=args.max_games,
    )
    jobs = build_jobs(spec)
    print(f"{len(jobs)} games planned ({len(bots)} bots, format={args.format}, "
          f"{args.time}ms/move, {args.workers} workers)")

    with Database(args.db) as db:
        for s in reg:
            db.register_bot(s)
        for r in default_rulesets():
            db.register_ruleset(r)

        last = [0.0]

        def progress(done: int, total: int, result: dict[str, Any]) -> None:
            now = time.perf_counter()
            if now - last[0] < 0.5 and done < total:
                return
            last[0] = now
            pct = done / max(1, total) * 100
            print(f"\r  {done}/{total} ({pct:5.1f}%)", end="", flush=True)

        summary = run_jobs(spec, jobs, db, progress=progress, resume=not args.no_resume)
        print()
        print(json.dumps(summary, indent=2))
        _print_leaderboard(db, args.rules)
    return 0


def _print_leaderboard(db: Database, rules_id: str) -> None:
    from .rating import leaderboard

    games = db.games(rules_id=rules_id)
    rows = leaderboard(games)
    print(f"\n{'#':>2} {'bot':24s} {'elo':>6s} {'g':>4s} {'w':>4s} {'d':>3s} {'l':>4s} {'rate':>6s}")
    print("-" * 66)
    for r in rows:
        print(f"{r['rank']:2d} {r['bot']:24s} {r['elo']:6.1f} {r['games']:4d} {r['wins']:4d} "
              f"{r['draws']:3d} {r['losses']:4d} {r['score_rate']:6.3f}")


def cmd_benchmark(args: argparse.Namespace) -> int:
    """Play a bot against a fixed reference set and report the score."""
    from .tournament import TournamentSpec, build_jobs, run_jobs

    reg = get_registry(reload=True)
    if args.bot not in reg:
        raise SystemExit(f"unknown bot '{args.bot}'")
    opponents = args.against.split(",") if args.against else ["random", "greedy-loser", "positional", "hybrid"]
    bots = [args.bot] + list(dict.fromkeys(o.strip() for o in opponents
                                            if o.strip() and o.strip() != args.bot))
    if len(bots) == 1:
        raise SystemExit("choose at least one different opponent")
    for bot in bots:
        if bot not in reg:
            raise SystemExit(f"unknown bot '{bot}'")
        if not reg.get(bot).official and not args.allow_untrusted:
            raise SystemExit(f"'{bot}' is community code; review it first, then pass --allow-untrusted")
    spec = TournamentSpec(
        name=f"benchmark {args.bot}", rules_id=args.rules, bots=bots, format="gauntlet",
        opening_count=args.openings, time_per_move_ms=args.time, seed=args.seed,
        workers=args.workers, phase="benchmark", allow_untrusted=args.allow_untrusted,
    )
    jobs = build_jobs(spec)
    print(f"benchmarking {args.bot} over {len(jobs)} games")
    with Database(args.db) as db:
        for s in reg:
            db.register_bot(s)
        summary = run_jobs(spec, jobs, db, resume=True)
        games = [g for job in jobs if (g := db.game(job.game_id)) is not None]
    print(json.dumps(summary, indent=2))
    from .rating import aggregate

    st = aggregate(games)
    name = reg.get(args.bot).name
    s = st.get(name)
    if s:
        print(f"\n{name}: {s.games} games, {s.wins}W {s.draws}D {s.losses}L, "
              f"score rate {s.score_rate:.3f}, avg discs {s.avg_discs:.1f}")
        for opp, (w, d, l) in sorted(s.opponents.items()):
            print(f"   vs {opp:24s} {w}W {d}D {l}L")
    return int(len(games) != len(jobs) or any(g["violations"] for g in games))


def cmd_replay(args: argparse.Namespace) -> int:
    from engine.core import replay_moves

    with Database(args.db) as db:
        g = db.game(args.game_id)
        if g is None:
            raise SystemExit(f"no game '{args.game_id}'")
        states = replay_moves(Position.from_key(g["initial_key"]), g["moves"])
        if args.json:
            print(json.dumps(g, indent=2))
            return 0
        step = max(1, len(states) // max(1, args.frames))
        for i in range(0, len(states), step):
            st = states[i]
            print(f"\nply {i}  to move: {'B' if st.to_move == BLACK else 'W'}")
            print(st)
        print(f"\nfinal {g['black_count']}:{g['white_count']} winner={g['winner']} reason={g['reason']}")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    from .rating import leaderboard

    with Database(args.db) as db:
        counts = db.counts()
        print(json.dumps(counts, indent=2))
        for r in default_rulesets():
            games = db.games(rules_id=r.id)
            if not games:
                continue
            rows = leaderboard(games)
            print(f"\n{r.id}: {len(games)} games, {len(rows)} bots")
            for row in rows[: args.top]:
                print(f"  {row['rank']:2d} {row['bot']:26s} elo={row['elo']:7.1f} "
                      f"g={row['games']:4d} rate={row['score_rate']:.3f}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from .export import export_all

    reg = get_registry(reload=True)
    with Database(args.db) as db:
        for s in reg:
            db.register_bot(s)
        for r in default_rulesets():
            db.register_ruleset(r)
        out = Path(args.out)
        summary = export_all(db, out, registry=reg)
    print(json.dumps(summary, indent=2))
    print(f"written to {out}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Check a bot directory: metadata, entry file, and a live protocol handshake."""
    from .protocol import PROTOCOL_VERSION
    from .sandbox import SandboxLimits, SandboxProcess, make_workdir, cleanup_workdir

    path = Path(args.bot).resolve()
    problems: list[str] = []
    meta_path = path / "bot.json"
    if not meta_path.exists():
        raise SystemExit(f"{path} has no bot.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    for field_name in ("id", "name", "author", "version", "language", "entry"):
        if field_name not in meta:
            problems.append(f"bot.json missing '{field_name}'")
    entry_name = meta.get("entry")
    entry = (path / entry_name).resolve() if isinstance(entry_name, str) else path
    if not entry.is_relative_to(path) or not entry.is_file():
        problems.append("entry must be a file within the bot directory")
    elif meta.get("language") == "python":
        try:
            ast.parse(entry.read_text(encoding="utf-8"), filename=str(entry))
        except (OSError, SyntaxError, UnicodeError) as err:
            problems.append(f"cannot parse Python entry: {err}")

    if problems:
        print("FAILED metadata checks:")
        for p in problems:
            print("  -", p)
        return 1

    if not args.allow_untrusted:
        print(f"metadata: ok ({meta['id']} v{meta['version']}, {meta['language']})")
        print("protocol: skipped; review the bot before using --allow-untrusted")
        return 0

    # The opt-in applies only to reviewed code on the local backend.
    run = meta.get("run") or ([sys.executable, str(entry)] if meta.get("language") == "python" else [str(entry)])
    workdir = make_workdir("arena-validate-")
    ok = False
    detail = ""
    try:
        with SandboxProcess(run, cwd=workdir, limits=SandboxLimits(wall_seconds=20)) as proc:
            from .protocol import decode, encode, hello_message

            proc.send(encode(hello_message("validator", "0.1")))
            hello = decode(proc.readline(5).decode())
            if hello.get("type") not in ("hello", "ready"):
                detail = f"expected hello, got {hello.get('type')}"
            elif int(hello.get("protocol", 0)) != PROTOCOL_VERSION:
                detail = f"protocol {hello.get('protocol')} != {PROTOCOL_VERSION}"
            else:
                proc.send(encode({"type": "init", "game_id": "validate", "you": 1,
                                  "rules": {"id": "anti-8", "mode": "anti", "size": 8},
                                  "size": 8, "budget": {"move_ms": 500, "total_ms": 5000},
                                  "seed": 1, "opponent": "validator"}))
                ready = decode(proc.readline(5).decode())
                if ready.get("type") != "ready":
                    detail = f"expected ready, got {ready.get('type')}"
                else:
                    pos = Position.start(8)
                    legal = pos.legal_moves()
                    proc.send(encode({
                        "type": "move", "game_id": "validate",
                        "rules": {"id": "anti-8", "mode": "anti", "size": 8},
                        "board": {"size": 8, "rows": ["".join(row) for row in pos.to_rows()]},
                        "you": 1, "to_move": 1, "move_no": 0,
                        "legal_moves": [[m // 8, m % 8] for m in legal],
                        "budget": {"move_ms": 500, "total_ms": 5000, "remaining_ms": 5000},
                        "objective": {"objective": "anti", "visibility": "public", "target": None},
                        "history": [], "seed": 1,
                    }))
                    reply = decode(proc.readline(3).decode())
                    if reply.get("type") != "move":
                        detail = f"expected move, got {reply.get('type')}"
                    else:
                        from .protocol import parse_move

                        r, c = parse_move(reply, 8)
                        if r * 8 + c not in legal:
                            detail = f"illegal move ({r},{c})"
                        else:
                            ok = True
                            detail = f"move ({r},{c}) accepted"
    except Exception as exc:  # noqa: BLE001
        detail = f"{type(exc).__name__}: {exc}"
    finally:
        cleanup_workdir(workdir)

    print(f"metadata: ok ({meta['id']} v{meta['version']}, {meta['language']})")
    print(f"protocol: {'ok' if ok else 'FAILED'} — {detail}")
    return 0 if ok else 1


def cmd_register(args: argparse.Namespace) -> int:
    src = Path(args.bot).resolve()
    meta_path = src / "bot.json"
    if not meta_path.exists():
        raise SystemExit("source has no bot.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    author = meta.get("author", "unknown")
    dest = ROOT / "bots" / "community" / author / meta["id"] / f"v{meta['version']}"
    dest.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name.startswith(".") or item.name in ("build", "__pycache__"):
            continue
        target = dest / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)
    print(f"registered {meta['id']} v{meta['version']} -> {dest.relative_to(ROOT)}")
    print("next: arena validate --bot", dest.relative_to(ROOT), "then run it with --allow-untrusted")
    return 0


def cmd_db_check(args: argparse.Namespace) -> int:
    with Database(args.db) as db:
        problems = db.integrity_check()
        counts = db.counts()
    print(json.dumps(counts, indent=2))
    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print("  -", p)
        return 1
    print("\nintegrity: ok")
    return 0


def cmd_db_import(args: argparse.Namespace) -> int:
    with Database(args.db) as db:
        n = db.import_jsonl(args.path)
        counts = db.counts()
    print(f"imported {n} games; database now holds {counts['games']}")
    return 0


def cmd_db_export(args: argparse.Namespace) -> int:
    with Database(args.db) as db:
        n = db.export_jsonl(args.out, rules_id=args.rules)
    print(f"exported {n} games to {args.out}")
    return 0


def cmd_db_backup(args: argparse.Namespace) -> int:
    with Database(args.db) as db:
        target = db.backup(args.out)
    print("backup written to", target)
    return 0


def cmd_train(args: argparse.Namespace) -> int:
    from evolution.trainer import TrainConfig, train

    cfg = TrainConfig(
        generations=args.generations,
        population=args.population,
        games_per_eval=args.games,
        mutation_rate=args.mutation,
        elite=args.elite,
        seed=args.seed,
        time_per_move_ms=args.time,
        workers=args.workers,
        budget_seconds=args.budget,
        rules_id=args.rules,
        resume=args.resume,
        run_name=args.run,
        opponents=args.opponents.split(",") if args.opponents else None,
    )
    summary = train(cfg, verbose=True)
    print(json.dumps(summary, indent=2))
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    from evolution.evaluation import evaluate_candidate

    result = evaluate_candidate(
        Path(args.bot), rules_id=args.rules, games=args.games,
        time_per_move_ms=args.time, seed=args.seed, verbose=True,
    )
    print(json.dumps(result, indent=2))
    return 0


def cmd_promote(args: argparse.Namespace) -> int:
    from evolution.evaluation import promote

    ok = promote(Path(args.bot), min_score=args.min_score, verbose=True)
    return 0 if ok else 1


def cmd_selftest(args: argparse.Namespace) -> int:
    """Fast end-to-end check: engine, bitboard, a real game, rating, export."""
    from engine import bitboard as bb
    from .runner import InProcessPlayer, MatchConfig, play_game

    print("engine", ENGINE_VERSION)
    pos = Position.start(8)
    p, o = bb.from_position(pos)
    assert sorted(bb.BBPosition.from_position(pos).legal_moves()) == sorted(pos.legal_moves())
    print("bitboard/reference legal moves agree")

    reg = get_registry(reload=True)
    rules = _rules(args.rules, 40, 4000)
    a = InProcessPlayer(reg.load_instance("random"), "random", "1.0")
    b = InProcessPlayer(reg.load_instance("greedy-loser"), "greedy-loser", "1.0")
    rec, _ = play_game(a, b, MatchConfig(rules=rules, seed=1))
    print(f"game ok: {rec.black_count}:{rec.white_count} winner={rec.winner} plies={len(rec.moves)}")
    assert rec.reason == "normal"

    from .rating import leaderboard

    rows = leaderboard([rec.to_dict()])
    assert len(rows) == 2
    print("rating ok:", [(r["bot"], r["elo"]) for r in rows])
    print("selftest passed")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("install backend extras: pip install -e .[backend]")
    print(f"starting backend on http://{args.host}:{args.port}")
    uvicorn.run("backend.app.main:app", host=args.host, port=args.port, reload=args.reload)
    return 0


# --------------------------------------------------------------------------
# parser
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="arena", description="Anti-Othello Arena CLI")
    p.add_argument("--db", default=str(ROOT / "data" / "arena.db"), help="SQLite path")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("list-bots", help="list discovered bots")
    s.set_defaults(func=cmd_list_bots)

    s = sub.add_parser("play", help="play a single game")
    s.add_argument("--black", default="random")
    s.add_argument("--white", default="greedy-loser")
    s.add_argument("--rules", default="anti-8")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--time", type=int, default=None, help="ms per move")
    s.add_argument("--total-time", type=int, default=None, help="ms per side per game")
    s.add_argument("--opening-seed", type=int, default=None)
    s.add_argument("--opening-plies", type=int, default=4)
    s.add_argument("--verbose", action="store_true")
    s.add_argument("--save", default=None)
    s.add_argument("--allow-untrusted", action="store_true")
    s.add_argument("--isolation", default="local", choices=["local", "docker"])
    s.set_defaults(func=cmd_play)

    s = sub.add_parser("tournament", help="run a tournament")
    s.add_argument("--bots", default="all")
    s.add_argument("--rules", default="anti-8")
    s.add_argument("--format", default="round-robin",
                   choices=["round-robin", "double-round-robin", "swiss", "gauntlet", "pairs"])
    s.add_argument("--openings", type=int, default=2, help="random openings per pairing")
    s.add_argument("--opening-plies", type=int, default=4)
    s.add_argument("--time", type=int, default=150)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--max-games", type=int, default=0)
    s.add_argument("--phase", default="ladder")
    s.add_argument("--name", default=None)
    s.add_argument("--no-resume", action="store_true")
    s.add_argument("--allow-untrusted", action="store_true")
    s.set_defaults(func=cmd_tournament)

    s = sub.add_parser("benchmark", help="benchmark one bot against references")
    s.add_argument("--bot", required=True)
    s.add_argument("--against", default=None)
    s.add_argument("--rules", default="anti-8")
    s.add_argument("--openings", type=int, default=2)
    s.add_argument("--time", type=int, default=150)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--allow-untrusted", action="store_true")
    s.set_defaults(func=cmd_benchmark)

    s = sub.add_parser("replay", help="print a stored game")
    s.add_argument("--game-id", required=True)
    s.add_argument("--frames", type=int, default=6)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_replay)

    s = sub.add_parser("stats", help="database and leaderboard summary")
    s.add_argument("--top", type=int, default=5)
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("export", help="write the static site data")
    s.add_argument("--out", default=str(ROOT / "frontend" / "public" / "data"))
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("validate", help="validate a bot directory and protocol")
    s.add_argument("--bot", required=True)
    s.add_argument("--allow-untrusted", action="store_true", help="run the live handshake on reviewed code")
    s.set_defaults(func=cmd_validate)

    s = sub.add_parser("register", help="copy a bot into bots/community")
    s.add_argument("--bot", required=True)
    s.set_defaults(func=cmd_register)

    s = sub.add_parser("db-check", help="integrity check")
    s.set_defaults(func=cmd_db_check)

    s = sub.add_parser("db-import", help="rebuild games from a JSONL archive")
    s.add_argument("--path", required=True)
    s.set_defaults(func=cmd_db_import)

    s = sub.add_parser("db-export", help="archive games as JSONL")
    s.add_argument("--out", default=str(ROOT / "data" / "public" / "games.jsonl"))
    s.add_argument("--rules", default=None)
    s.set_defaults(func=cmd_db_export)

    s = sub.add_parser("db-backup", help="backup the database")
    s.add_argument("--out", default=str(ROOT / "data" / "backup" / "arena.db"))
    s.set_defaults(func=cmd_db_backup)

    s = sub.add_parser("train", help="evolve the Evolution bot")
    s.add_argument("--generations", type=int, default=10)
    s.add_argument("--population", type=int, default=12)
    s.add_argument("--games", type=int, default=6, help="games per genome per generation")
    s.add_argument("--mutation", type=float, default=0.25)
    s.add_argument("--elite", type=int, default=2)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--time", type=int, default=60)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--budget", type=float, default=0, help="seconds; 0 = unlimited")
    s.add_argument("--rules", default="anti-8")
    s.add_argument("--run", default="evolution")
    s.add_argument("--opponents", default=None, help="comma separated bot ids")
    s.add_argument("--resume", action="store_true")
    s.set_defaults(func=cmd_train)

    s = sub.add_parser("evaluate", help="evaluate a candidate genome")
    s.add_argument("--bot", required=True)
    s.add_argument("--rules", default="anti-8")
    s.add_argument("--games", type=int, default=40)
    s.add_argument("--time", type=int, default=80)
    s.add_argument("--seed", type=int, default=99)
    s.set_defaults(func=cmd_evaluate)

    s = sub.add_parser("promote", help="promote a candidate to official champion")
    s.add_argument("--bot", required=True)
    s.add_argument("--min-score", type=float, default=0.55)
    s.set_defaults(func=cmd_promote)

    s = sub.add_parser("selftest", help="fast end-to-end check")
    s.add_argument("--rules", default="anti-8")
    s.set_defaults(func=cmd_selftest)

    s = sub.add_parser("serve", help="run the optional backend")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--reload", action="store_true")
    s.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    _utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
