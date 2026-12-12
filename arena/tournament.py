"""Tournament manager: job generation, parallel execution, resume, retries.

Design constraints that shaped this module:

* **Every pairing is colour-balanced.**  For each opening the two bots meet
  twice, once as black and once as white.  First-move advantage is a real
  effect in Anti-Othello, so an unbalanced schedule would silently bias Elo.
* **Jobs are content-addressed.**  ``game_id`` is a hash of
  (rules, black, white, opening, seed), so re-running a tournament skips games
  that already exist instead of duplicating them, and a resume is exact.
* **Workers never touch the database.**  They return finished records; the
  parent process is the only writer.
* **Failures are classified, not swallowed.**  A crashed worker is retried, a
  bot violation is recorded as a real (lost) game, and an infrastructure error
  is reported as such.
"""

from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import random
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from engine.core import BLACK, WHITE, Position
from engine.rules import RuleSet, build_initial, default_rulesets

from .registry import BotSpec, get_registry
from .runner import InProcessPlayer, MatchConfig, SubprocessPlayer, play_game

FORMATS = ("round-robin", "double-round-robin", "swiss", "gauntlet", "pairs")


# --------------------------------------------------------------------------
# Job model
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Job:
    rules_id: str
    black: str
    white: str
    opening_key: str | None
    seed: int
    phase: str = "ladder"

    @property
    def game_id(self) -> str:
        raw = f"{self.rules_id}|{self.black}|{self.white}|{self.opening_key}|{self.seed}|{self.phase}"
        return "g" + hashlib.sha1(raw.encode()).hexdigest()[:16]


@dataclass
class TournamentSpec:
    name: str
    rules_id: str
    bots: list[str]
    format: str = "round-robin"
    opening_plies: int = 4
    opening_count: int = 4
    opening_seed_base: int = 1000
    include_standard_opening: bool = True
    rounds: int = 1
    time_per_move_ms: int = 200
    time_total_ms: int = 60_000
    seed: int = 1
    phase: str = "ladder"
    allow_untrusted: bool = False
    workers: int = 1
    retries: int = 2
    max_games: int = 0
    notes: str = ""

    def ruleset(self) -> RuleSet:
        for r in default_rulesets():
            if r.id == self.rules_id:
                break
        else:
            raise KeyError(f"unknown ruleset '{self.rules_id}'")
        from dataclasses import replace

        return replace(r, time_per_move_ms=self.time_per_move_ms,
                       time_total_ms=self.time_total_ms)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "rules_id": self.rules_id, "bots": list(self.bots),
            "format": self.format, "opening_plies": self.opening_plies,
            "opening_count": self.opening_count, "rounds": self.rounds,
            "time_per_move_ms": self.time_per_move_ms, "seed": self.seed,
            "phase": self.phase, "notes": self.notes,
        }


def make_openings(spec: TournamentSpec) -> list[Position | None]:
    """Deterministic opening set: the classic start plus random openings."""
    from engine.openings import generate_opening

    out: list[Position | None] = []
    if spec.include_standard_opening:
        out.append(None)  # None means "classic start"
    for i in range(spec.opening_count):
        out.append(generate_opening(8 if spec.rules_id.endswith("8") else _size_of(spec.rules_id),
                                    spec.opening_plies, spec.opening_seed_base + i))
    return out


def _size_of(rules_id: str) -> int:
    for r in default_rulesets():
        if r.id == rules_id:
            return r.size
    return 8


def round_robin_pairs(bots: Sequence[str]) -> list[tuple[str, str]]:
    bots = sorted(bots)
    return [(a, b) for i, a in enumerate(bots) for b in bots[i + 1:]]


def build_jobs(spec: TournamentSpec) -> list[Job]:
    """Deterministic job list for the non-Swiss formats."""
    if spec.format not in FORMATS:
        raise ValueError(f"unknown format '{spec.format}' (choose from {FORMATS})")
    openings = make_openings(spec)
    jobs: list[Job] = []

    def add_pair(a: str, b: str, opening: Position | None, idx: int) -> None:
        key = opening.to_key() if opening is not None else None
        base = spec.seed * 7919 + idx * 131
        jobs.append(Job(spec.rules_id, a, b, key, base, spec.phase))
        jobs.append(Job(spec.rules_id, b, a, key, base + 1, spec.phase))

    if spec.format in ("round-robin", "double-round-robin", "swiss"):
        pairs = round_robin_pairs(spec.bots)
        for i, (a, b) in enumerate(pairs):
            for j, opening in enumerate(openings):
                add_pair(a, b, opening, i * 17 + j)
        if spec.format == "double-round-robin":
            # a second full cycle with a different opening seed
            for i, (a, b) in enumerate(pairs):
                for j in range(spec.opening_count):
                    from engine.openings import generate_opening

                    op = generate_opening(
                        8 if spec.rules_id.endswith("8") else _size_of(spec.rules_id),
                        spec.opening_plies, spec.opening_seed_base + 500 + j,
                    )
                    add_pair(a, b, op, 9000 + i * 17 + j)
    elif spec.format == "gauntlet":
        anchor = spec.bots[0]
        for i, challenger in enumerate(spec.bots[1:]):
            for j, opening in enumerate(openings):
                add_pair(anchor, challenger, opening, i * 17 + j)
    elif spec.format == "pairs":
        if len(spec.bots) != 2:
            raise ValueError("pairs format needs exactly two bots")
        a, b = spec.bots
        for j, opening in enumerate(openings):
            add_pair(a, b, opening, j)

    if spec.max_games:
        jobs = jobs[: spec.max_games]
    return jobs


# --------------------------------------------------------------------------
# Worker (runs in a subprocess)
# --------------------------------------------------------------------------

_CLASS_CACHE: dict[str, Any] = {}
_REG = None


def _registry():
    global _REG
    if _REG is None:
        _REG = get_registry()
    return _REG


def _make_player(bot_id: str, spec: BotSpec, allow_untrusted: bool):
    if spec.language == "python" and spec.official:
        cls = _CLASS_CACHE.get(bot_id)
        if cls is None:
            cls = type(_registry().load_instance(bot_id))
            _CLASS_CACHE[bot_id] = cls
        return InProcessPlayer(cls(), spec.name, spec.version)
    if not spec.official and not allow_untrusted:
        raise PermissionError(f"community bot '{bot_id}' requires --allow-untrusted")
    from .sandbox import get_backend

    return SubprocessPlayer(spec, backend=get_backend("local"))


def _run_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Top-level so it can be pickled by ProcessPoolExecutor."""
    t0 = time.perf_counter()
    try:
        rules = RuleSet.from_dict(payload["rules"])
        opening = Position.from_key(payload["opening_key"]) if payload.get("opening_key") else build_initial(rules)
        reg = _registry()
        bspec, wspec = reg.get(payload["black"]), reg.get(payload["white"])
        black = _make_player(payload["black"], bspec, payload["allow_untrusted"])
        white = _make_player(payload["white"], wspec, payload["allow_untrusted"])
        cfg = MatchConfig(
            rules=rules, seed=payload["seed"], opening=opening,
            game_id=payload["game_id"],
        )
        record, diag = play_game(black, white, cfg)
        return {
            "ok": True,
            "game_id": payload["game_id"],
            "record": record.to_dict(),
            "diag": {k: diag.get(k) for k in ("violation_detail", "plies", "outcome")},
            "meta": {
                "game_id": payload["game_id"],
                "black_version": bspec.version,
                "white_version": wspec.version,
                "opening_id": payload.get("opening_id", ""),
                "tournament_id": payload.get("tournament_id", ""),
                "phase": payload.get("phase", "ladder"),
                "time_per_move_ms": rules.time_per_move_ms,
            },
            "elapsed": time.perf_counter() - t0,
        }
    except Exception as exc:  # noqa: BLE001 - reported, retried, classified
        return {
            "ok": False,
            "game_id": payload.get("game_id"),
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=4),
            "elapsed": time.perf_counter() - t0,
        }


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------

ProgressFn = Callable[[int, int, dict[str, Any]], None]


def existing_game_ids(db: Any, ids: Iterable[str]) -> set[str]:
    ids = list(ids)
    found: set[str] = set()
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        q = ",".join("?" * len(chunk))
        for row in db.query(f"SELECT id FROM games WHERE id IN ({q})", chunk):
            found.add(row["id"])
    return found


def run_jobs(
    spec: TournamentSpec,
    jobs: Sequence[Job],
    db: Any,
    *,
    progress: ProgressFn | None = None,
    resume: bool = True,
) -> dict[str, Any]:
    rules = spec.ruleset()
    tournament_id = f"t{int(time.time())}{random.randint(100, 999)}"
    db.record_tournament(tournament_id, spec.name, spec.rules_id, spec.format, spec.to_dict())

    todo = list(jobs)
    if resume:
        done = existing_game_ids(db, (j.game_id for j in todo))
        todo = [j for j in todo if j.game_id not in done]
        skipped = len(jobs) - len(todo)
    else:
        skipped = 0

    payloads = []
    for job in todo:
        opening_id = ""
        if job.opening_key:
            from engine.openings import opening_id as oid

            opening_id = oid(Position.from_key(job.opening_key), 0)
        payloads.append({
            "rules": rules.to_dict(),
            "black": job.black,
            "white": job.white,
            "opening_key": job.opening_key,
            "seed": job.seed,
            "game_id": job.game_id,
            "phase": job.phase,
            "allow_untrusted": spec.allow_untrusted,
            "opening_id": opening_id,
            "tournament_id": tournament_id,
        })

    results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    started = time.perf_counter()

    def handle(result: dict[str, Any], attempt: int) -> None:
        if result["ok"]:
            results.append(result)
            db.insert_games([(result["record"], result["meta"])])
        else:
            if attempt < spec.retries:
                return  # caller retries
            failures.append(result)
            db.event("match_failed", result.get("error", "unknown"), result.get("traceback", ""))
        if progress:
            progress(len(results) + len(failures), len(todo), result)

    if spec.workers <= 1:
        for i, payload in enumerate(payloads):
            result = _run_job(payload)
            attempt = 0
            while not result["ok"] and attempt < spec.retries:
                attempt += 1
                result = _run_job(payload)
            handle(result, attempt)
    else:
        ctx = mp.get_context("spawn" if os.name == "nt" else "fork")
        with ProcessPoolExecutor(max_workers=spec.workers, mp_context=ctx) as pool:
            futures = {pool.submit(_run_job, p): p for p in payloads}
            retry: list[dict[str, Any]] = []
            for fut in as_completed(futures):
                payload = futures[fut]
                try:
                    result = fut.result()
                except Exception as exc:  # noqa: BLE001
                    result = {"ok": False, "game_id": payload["game_id"],
                              "error": f"worker crashed: {exc}", "traceback": ""}
                if not result["ok"]:
                    retry.append(payload)
                else:
                    handle(result, 0)
            for attempt in range(1, spec.retries + 1):
                if not retry:
                    break
                again: list[dict[str, Any]] = []
                with ProcessPoolExecutor(max_workers=spec.workers, mp_context=ctx) as pool:
                    futures = {pool.submit(_run_job, p): p for p in retry}
                    for fut in as_completed(futures):
                        payload = futures[fut]
                        try:
                            result = fut.result()
                        except Exception as exc:  # noqa: BLE001
                            result = {"ok": False, "game_id": payload["game_id"],
                                      "error": f"worker crashed: {exc}", "traceback": ""}
                        if result["ok"]:
                            handle(result, attempt)
                        else:
                            again.append(payload)
                retry = again
            for payload in retry:
                failures.append({"ok": False, "game_id": payload["game_id"],
                                 "error": "exhausted retries"})
                db.event("match_failed", "exhausted retries", {"game_id": payload["game_id"]})

    db.finish_tournament(tournament_id)
    elapsed = time.perf_counter() - started
    summary = {
        "tournament_id": tournament_id,
        "requested": len(jobs),
        "played": len(results),
        "skipped_existing": skipped,
        "failed": len(failures),
        "elapsed_s": round(elapsed, 2),
        "games_per_minute": round(len(results) / elapsed * 60, 1) if elapsed > 0 else 0.0,
        "violations": sum(1 for r in results if r["record"]["reason"] != "normal"),
    }
    db.event("tournament_finished", spec.name, summary)
    return summary


# --------------------------------------------------------------------------
# Swiss
# --------------------------------------------------------------------------

def swiss_jobs(
    spec: TournamentSpec,
    standings: dict[str, float],
    played: set[tuple[str, str]],
    round_index: int,
) -> list[Job]:
    """Pair players with similar scores, avoiding repeat pairings."""
    order = sorted(standings, key=lambda b: (-standings[b], b))
    openings = make_openings(spec)
    jobs: list[Job] = []
    used: set[str] = set()
    for i, a in enumerate(order):
        if a in used:
            continue
        partner = None
        for b in order[i + 1:]:
            if b in used:
                continue
            if (a, b) in played or (b, a) in played:
                continue
            partner = b
            break
        if partner is None:
            continue
        used.add(a)
        used.add(partner)
        opening = openings[(round_index + i) % len(openings)]
        key = opening.to_key() if opening is not None else None
        base = spec.seed * 104729 + round_index * 1000 + i * 7
        jobs.append(Job(spec.rules_id, a, partner, key, base, spec.phase))
        jobs.append(Job(spec.rules_id, partner, a, key, base + 1, spec.phase))
    return jobs
