"""Static export for GitHub Pages.

The site is a pure static bundle, so every number it shows must be computed
here, from the database, at build time.  Nothing on the page is hard-coded and
nothing is fetched from a server.

Layout written under ``frontend/public/data/``::

    meta.json                 counts, generation time, engine version
    bots.json                 catalogue + aggregate stats
    leaderboard.json          per-ruleset ranking tables
    games.json                index of replayable games (recent first)
    replays/<id>.json         one file per replay
    analytics.json            head-to-head, families, heatmap, curves
    evolution.json            training runs, generations, champion genome
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from engine import ENGINE_VERSION
from engine.core import BLACK, WHITE, Position, replay_moves
from engine.rules import default_rulesets

from .rating import BotStats, aggregate, compute_elo, compute_glicko2, head_to_head, leaderboard

MAX_REPLAYS = 240
CURVE_SAMPLE = 600


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------
# Analytics
# --------------------------------------------------------------------------

def _move_heatmap(games: Sequence[dict[str, Any]], size: int = 8) -> dict[str, Any]:
    freq = Counter()
    wins = Counter()
    total = 0
    for g in games:
        if g["size"] != size:
            continue
        movers = g.get("movers") or []
        for i, mv in enumerate(g["moves"]):
            freq[mv] += 1
            total += 1
            if g["winner"] != 0 and i < len(movers) and g["winner"] == movers[i]:
                wins[mv] += 1
    cells = []
    for idx in range(size * size):
        n = freq.get(idx, 0)
        w = wins.get(idx, 0)
        cells.append({
            "row": idx // size,
            "col": idx % size,
            "count": n,
            "share": round(n / total, 5) if total else 0.0,
            "win_rate": round(w / n, 4) if n >= 5 else None,
        })
    return {"size": size, "total_moves": total, "cells": cells}


def _disc_curves(games: Sequence[dict[str, Any]], size: int = 8) -> dict[str, Any]:
    """Average disc count and mobility per ply, split by eventual result."""
    winner_curve: list[list[float]] = [[] for _ in range(size * size + 1)]
    loser_curve: list[list[float]] = [[] for _ in range(size * size + 1)]
    mobility: list[list[float]] = [[] for _ in range(size * size + 1)]
    sampled = 0
    for g in games:
        if g["size"] != size or not g["moves"]:
            continue
        try:
            states = replay_moves(Position.from_key(g["initial_key"]), g["moves"])
        except Exception:  # noqa: BLE001 - a corrupt record must not break export
            continue
        sampled += 1
        for ply, st in enumerate(states[: size * size + 1]):
            b, w = st.counts()
            if g["winner"] == BLACK:
                win_c, lose_c = b, w
            elif g["winner"] == WHITE:
                win_c, lose_c = w, b
            else:
                win_c = lose_c = (b + w) / 2
            winner_curve[ply].append(win_c)
            loser_curve[ply].append(lose_c)
            mobility[ply].append(len(st.legal_moves()))
    def mean(rows: list[list[float]]) -> list[float | None]:
        return [round(sum(r) / len(r), 2) if r else None for r in rows]
    return {
        "sample": sampled,
        "winner_discs": mean(winner_curve),
        "loser_discs": mean(loser_curve),
        "mobility": mean(mobility),
    }


def _family_matrix(games: Sequence[dict[str, Any]], family_of: dict[str, str]) -> dict[str, Any]:
    families = sorted(set(family_of.values()))
    table = {a: {b: {"wins": 0, "losses": 0, "draws": 0} for b in families} for a in families}
    for g in games:
        fb = family_of.get(g["black_bot"], "other")
        fw = family_of.get(g["white_bot"], "other")
        if fb == fw:
            continue
        if g["winner"] == BLACK:
            table[fb][fw]["wins"] += 1
            table[fw][fb]["losses"] += 1
        elif g["winner"] == WHITE:
            table[fw][fb]["wins"] += 1
            table[fb][fw]["losses"] += 1
        else:
            table[fb][fw]["draws"] += 1
            table[fw][fb]["draws"] += 1
    return {"families": families, "matrix": table}


def _side_advantage(games: Sequence[dict[str, Any]]) -> dict[str, Any]:
    per_rules: dict[str, dict[str, Any]] = {}
    for g in games:
        r = per_rules.setdefault(g["rules_id"], {"games": 0, "black_wins": 0,
                                                 "white_wins": 0, "draws": 0})
        r["games"] += 1
        if g["winner"] == BLACK:
            r["black_wins"] += 1
        elif g["winner"] == WHITE:
            r["white_wins"] += 1
        else:
            r["draws"] += 1
    for r in per_rules.values():
        n = max(1, r["games"])
        r["black_rate"] = round(r["black_wins"] / n, 4)
        r["white_rate"] = round(r["white_wins"] / n, 4)
        r["draw_rate"] = round(r["draws"] / n, 4)
    total = len(games)
    bw = sum(1 for g in games if g["winner"] == BLACK)
    dr = sum(1 for g in games if g["winner"] == 0)
    return {
        "overall": {
            "games": total,
            "black_rate": round(bw / total, 4) if total else 0.0,
            "draw_rate": round(dr / total, 4) if total else 0.0,
        },
        "per_ruleset": per_rules,
    }


def _nontransitivity(matrix: dict[str, dict[str, dict[str, int]]], min_games: int = 4) -> list[dict[str, Any]]:
    """Find A beats B, B beats C, C beats A cycles with a clear margin."""
    bots = sorted(matrix)
    beats: dict[tuple[str, str], float] = {}
    for a in bots:
        for b, rec in matrix.get(a, {}).items():
            n = rec["wins"] + rec["losses"] + rec["draws"]
            if n >= min_games:
                beats[(a, b)] = (rec["wins"] + 0.5 * rec["draws"]) / n
    cycles: list[dict[str, Any]] = []
    seen: set[frozenset] = set()
    for (a, b), ab in beats.items():
        if ab < 0.6:
            continue
        for (b2, c), bc in beats.items():
            if b2 != b or bc < 0.6:
                continue
            ca = beats.get((c, a))
            if ca is None or ca < 0.6:
                continue
            key = frozenset((a, b, c))
            if key in seen:
                continue
            seen.add(key)
            cycles.append({
                "cycle": [a, b, c],
                "edges": [round(ab, 3), round(bc, 3), round(ca, 3)],
                "strength": round(min(ab, bc, ca), 3),
            })
    cycles.sort(key=lambda c: -c["strength"])
    return cycles[:12]


def _corner_effect(games: Sequence[dict[str, Any]], size: int = 8) -> dict[str, Any]:
    corners = {0, size - 1, size * (size - 1), size * size - 1}
    taken_first = {"win": 0, "draw": 0, "loss": 0}
    no_corner = {"win": 0, "draw": 0, "loss": 0}
    for g in games:
        if g["size"] != size or not g["moves"]:
            continue
        first = None
        for i, mv in enumerate(g["moves"]):
            if mv in corners:
                first = g["movers"][i] if i < len(g.get("movers") or []) else None
                break
        if first is None:
            continue
        bucket = taken_first
        if g["winner"] == 0:
            bucket["draw"] += 1
        elif g["winner"] == first:
            bucket["win"] += 1
        else:
            bucket["loss"] += 1
    n = sum(taken_first.values())
    return {
        "games_with_corner": n,
        "first_corner_win_rate": round(taken_first["win"] / n, 4) if n else None,
        "first_corner_draw_rate": round(taken_first["draw"] / n, 4) if n else None,
        "first_corner_loss_rate": round(taken_first["loss"] / n, 4) if n else None,
        "note": "Correlation only: the bot that takes a corner may already be winning for other reasons.",
    }


# --------------------------------------------------------------------------
# Main export
# --------------------------------------------------------------------------

def export_evolution(out: Path) -> dict[str, Any]:
    """Publish the evolution lab: champion genome, run history, promotions."""
    root = Path(__file__).resolve().parent.parent
    genome_path = root / "bots" / "official" / "evolution" / "genome.json"
    champion = None
    if genome_path.exists():
        g = json.loads(genome_path.read_text(encoding="utf-8"))
        champion = {
            "name": g.get("name", "Evolution"),
            "generation": int(g.get("generation", 0)),
            "weights": g.get("weights", {}),
            "search": g.get("search", {}),
            "hash": g.get("hash", ""),
            "fitness": g.get("fitness"),
        }

    runs = []
    runs_dir = root / "data" / "runs"
    if runs_dir.exists():
        for summary_path in sorted(runs_dir.glob("*/summary.json")):
            try:
                s = json.loads(summary_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            state_path = summary_path.parent / "state.json"
            config = {}
            if state_path.exists():
                try:
                    config = json.loads(state_path.read_text(encoding="utf-8")).get("config", {})
                except json.JSONDecodeError:
                    config = {}
            runs.append({
                "run": s.get("run", summary_path.parent.name),
                "generations_completed": s.get("generations_completed", 0),
                "best": s.get("best"),
                "history": s.get("history", []),
                "hall_of_fame_size": s.get("hall_of_fame_size", 0),
                "elapsed_s": s.get("elapsed_s", 0),
                "config": config,
            })
    runs.sort(key=lambda r: -r["generations_completed"])

    promotions = []
    champ_log = runs_dir / "champions.json"
    if champ_log.exists():
        try:
            promotions = json.loads(champ_log.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            promotions = []

    payload = {"generated_at": _now(), "champion": champion, "runs": runs,
               "promotions": promotions}
    _write(out / "evolution.json", payload)
    return payload


def export_all(
    db: Any,
    out_dir: Path | str,
    *,
    registry: Any = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "replays").mkdir(exist_ok=True)

    all_games = db.games()
    by_rules: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for g in all_games:
        by_rules[g["rules_id"]].append(g)

    # ---- bot catalogue -----------------------------------------------------
    family_of: dict[str, str] = {}
    catalogue: list[dict[str, Any]] = []
    specs = list(registry) if registry is not None else []
    spec_by_id = {s.id: s for s in specs}
    overall_stats = aggregate(all_games)
    for bot_name, st in overall_stats.items():
        spec = None
        for s in specs:
            if s.name == bot_name:
                spec = s
                break
        family_of[bot_name] = spec.strategy_family if spec else "community"
        entry = {
            "id": spec.id if spec else bot_name,
            "name": bot_name,
            "author": spec.author if spec else "community",
            "version": spec.version if spec else "?",
            "language": spec.language if spec else "?",
            "strategy": spec.strategy if spec else "unknown",
            "family": family_of[bot_name],
            "official": bool(spec.official) if spec else False,
            "summary": spec.meta.get("summary", "") if spec else "",
            "description": spec.meta.get("description", "") if spec else "",
            "strengths": spec.meta.get("strengths", []) if spec else [],
            "weaknesses": spec.meta.get("weaknesses", []) if spec else [],
            "tags": spec.meta.get("tags", []) if spec else [],
            "sizes": spec.sizes if spec else [],
            "modes": spec.modes if spec else [],
            "source_license": spec.source_license if spec else "unknown",
            "stats": st.to_dict(),
        }
        catalogue.append(entry)
    # bots that exist but have not played yet still belong in the catalogue
    for s in specs:
        if not any(c["name"] == s.name for c in catalogue):
            family_of[s.name] = s.strategy_family
            catalogue.append({
                "id": s.id, "name": s.name, "author": s.author, "version": s.version,
                "language": s.language, "strategy": s.strategy,
                "family": s.strategy_family, "official": s.official,
                "summary": s.meta.get("summary", ""),
                "description": s.meta.get("description", ""),
                "strengths": s.meta.get("strengths", []),
                "weaknesses": s.meta.get("weaknesses", []),
                "tags": s.meta.get("tags", []),
                "sizes": s.sizes, "modes": s.modes,
                "source_license": s.source_license,
                "stats": BotStats(bot=s.name).to_dict(),
            })
    catalogue.sort(key=lambda c: (not c["official"], -(c["stats"] or {}).get("games", 0), c["name"]))

    # ---- leaderboards ------------------------------------------------------
    boards: dict[str, Any] = {}
    for rules in default_rulesets():
        games = by_rules.get(rules.id, [])
        rows = leaderboard(games) if games else []
        by_name = {c["name"]: c for c in catalogue}
        for row in rows:
            meta = by_name.get(row["bot"], {})
            row["id"] = meta.get("id")
            row["author"] = meta.get("author")
            row["version"] = meta.get("version")
            row["strategy"] = meta.get("strategy")
            row["family"] = meta.get("family")
            row["official"] = meta.get("official", False)
        boards[rules.id] = {
            "ruleset": rules.to_dict(),
            "games": len(games),
            "rows": rows,
        }

    # ---- replay index ------------------------------------------------------
    replay_dir = out / "replays"
    for old in replay_dir.glob("*.json"):
        old.unlink()

    def interest(g: dict[str, Any]) -> tuple:
        # prefer decisive, long games between strong bots
        return (0 if g["reason"] == "normal" else 1, -len(g["moves"]), g["created_at"])

    chosen = sorted(all_games, key=interest)[:MAX_REPLAYS]
    index = []
    for g in chosen:
        gid = g["id"]
        _write(replay_dir / f"{gid}.json", {
            "id": gid,
            "rules_id": g["rules_id"],
            "size": g["size"],
            "initial_key": g["initial_key"],
            "black": g["black_bot"],
            "white": g["white_bot"],
            "seed": g["seed"],
            "moves": g["moves"],
            "movers": g["movers"],
            "times_ms": g["times_ms"],
            "black_count": g["black_count"],
            "white_count": g["white_count"],
            "winner": g["winner"],
            "reason": g["reason"],
            "created_at": g["created_at"],
            "engine_version": g["engine_version"],
        })
        index.append({
            "id": gid, "rules_id": g["rules_id"], "size": g["size"],
            "black": g["black_bot"], "white": g["white_bot"],
            "winner": g["winner"], "black_count": g["black_count"],
            "white_count": g["white_count"], "plies": len(g["moves"]),
            "reason": g["reason"], "created_at": g["created_at"],
        })
    index.sort(key=lambda r: r["created_at"], reverse=True)

    # ---- analytics ---------------------------------------------------------
    main_games = [g for g in all_games if g["size"] == 8 and g["rules_id"].startswith("anti")]
    sample = main_games[:CURVE_SAMPLE]
    analytics = {
        "generated_at": _now(),
        "games_analysed": len(main_games),
        "side_advantage": _side_advantage(all_games),
        "h2h": head_to_head(main_games),
        "families": _family_matrix(main_games, family_of),
        "heatmap": _move_heatmap(main_games),
        "curves": _disc_curves(sample),
        "nontransitivity": _nontransitivity(head_to_head(main_games)),
        "corner_effect": _corner_effect(main_games),
        "by_size": {
            size: {
                "games": len([g for g in all_games if g["size"] == size]),
                "avg_plies": round(
                    sum(len(g["moves"]) for g in all_games if g["size"] == size)
                    / max(1, len([g for g in all_games if g["size"] == size])), 2),
            }
            for size in sorted({g["size"] for g in all_games})
        },
    }

    # ---- write ------------------------------------------------------------
    _write(out / "bots.json", {"generated_at": _now(), "bots": catalogue})
    _write(out / "leaderboard.json", {"generated_at": _now(), "boards": boards})
    _write(out / "games.json", {"generated_at": _now(), "games": index})
    _write(out / "analytics.json", analytics)
    export_evolution(out)

    counts = db.counts()
    meta = {
        "generated_at": _now(),
        "engine_version": ENGINE_VERSION,
        "project": "Anti-Othello Arena",
        "counts": counts,
        "rulesets": [r.to_dict() for r in default_rulesets()],
        "games_total": len(all_games),
        "replays_published": len(index),
        "bots_total": len(catalogue),
        "mode": "static",
        "notes": "Static export. Live server-side play requires the optional backend.",
    }
    if extra:
        meta.update(extra)
    _write(out / "meta.json", meta)

    return {
        "bots": len(catalogue),
        "games": len(all_games),
        "replays": len(index),
        "rulesets": len(boards),
        "bytes": sum(f.stat().st_size for f in out.rglob("*.json")),
    }
