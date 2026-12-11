"""SQLite persistence with a single-writer discipline.

Why single writer
-----------------
SQLite in WAL mode tolerates many readers but only one writer.  Rather than let
parallel match workers fight over the write lock, the tournament runner does
all the work in worker processes and sends finished records back to the parent,
which is the only process that opens a write connection.  ``Database.write()``
additionally takes an immediate transaction and a process-local lock, so a
stray second writer fails fast instead of corrupting anything.

Nothing in this module imports bot code.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS players (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    url         TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bots (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    author      TEXT NOT NULL,
    strategy    TEXT,
    family      TEXT,
    official    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bot_versions (
    id          TEXT PRIMARY KEY,           -- bot@version
    bot_id      TEXT NOT NULL REFERENCES bots(id),
    version     TEXT NOT NULL,
    language    TEXT NOT NULL,
    entry       TEXT,
    source_hash TEXT,
    meta_json   TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    bot_id      TEXT NOT NULL,
    version     TEXT NOT NULL,
    submitter   TEXT,
    status      TEXT NOT NULL,              -- pending | approved | rejected | quarantined
    message     TEXT,
    created_at  TEXT NOT NULL,
    reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS rulesets (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    mode        TEXT NOT NULL,
    size        INTEGER NOT NULL,
    version     TEXT NOT NULL,
    json        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS openings (
    id          TEXT PRIMARY KEY,
    size        INTEGER NOT NULL,
    plies       INTEGER NOT NULL,
    seed        INTEGER NOT NULL,
    key         TEXT NOT NULL,
    phase       TEXT NOT NULL DEFAULT 'train',   -- train | validate | test
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tournaments (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    rules_id    TEXT NOT NULL,
    format      TEXT NOT NULL,
    config_json TEXT,
    status      TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS games (
    id              TEXT PRIMARY KEY,
    rules_id        TEXT NOT NULL,
    size            INTEGER NOT NULL,
    black_bot       TEXT NOT NULL,
    white_bot       TEXT NOT NULL,
    black_version   TEXT,
    white_version   TEXT,
    opening_id      TEXT,
    initial_key     TEXT NOT NULL,
    seed            INTEGER NOT NULL,
    engine_version  TEXT NOT NULL,
    time_per_move_ms INTEGER NOT NULL,
    moves_json      TEXT NOT NULL,
    movers_json     TEXT,
    times_json      TEXT,
    black_count     INTEGER NOT NULL,
    white_count     INTEGER NOT NULL,
    winner          INTEGER NOT NULL,
    reason          TEXT NOT NULL,
    violations_json TEXT,
    tournament_id   TEXT,
    phase           TEXT NOT NULL DEFAULT 'ladder',
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_games_rules ON games(rules_id);
CREATE INDEX IF NOT EXISTS idx_games_created ON games(created_at);
CREATE INDEX IF NOT EXISTS idx_games_pair ON games(black_bot, white_bot);

CREATE TABLE IF NOT EXISTS moves (
    game_id     TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply         INTEGER NOT NULL,
    player      INTEGER NOT NULL,
    row         INTEGER NOT NULL,
    col         INTEGER NOT NULL,
    flipped_json TEXT,
    ms          REAL,
    PRIMARY KEY (game_id, ply)
);

CREATE TABLE IF NOT EXISTS ratings (
    bot         TEXT NOT NULL,
    rules_id    TEXT NOT NULL,
    elo         REAL NOT NULL,
    elo_peak    REAL,
    glicko2     REAL,
    glicko2_rd  REAL,
    games       INTEGER NOT NULL,
    computed_at TEXT NOT NULL,
    PRIMARY KEY (bot, rules_id)
);

CREATE TABLE IF NOT EXISTS rating_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    bot         TEXT NOT NULL,
    rules_id    TEXT NOT NULL,
    elo         REAL NOT NULL,
    games       INTEGER NOT NULL,
    label       TEXT,
    snapshot_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS training_runs (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    rules_id    TEXT NOT NULL,
    config_json TEXT,
    status      TEXT NOT NULL,            -- running | paused | completed | failed
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    best_generation INTEGER,
    best_fitness REAL
);

CREATE TABLE IF NOT EXISTS generations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT NOT NULL REFERENCES training_runs(id),
    generation  INTEGER NOT NULL,
    best_fitness REAL,
    mean_fitness REAL,
    best_genome_json TEXT,
    stats_json  TEXT,
    created_at  TEXT NOT NULL,
    UNIQUE(run_id, generation)
);

CREATE TABLE IF NOT EXISTS genomes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT,
    generation  INTEGER,
    hash        TEXT NOT NULL,
    weights_json TEXT NOT NULL,
    search_json TEXT,
    fitness     REAL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_genomes_hash ON genomes(hash);

CREATE TABLE IF NOT EXISTS benchmarks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    bot         TEXT NOT NULL,
    rules_id    TEXT NOT NULL,
    metric      TEXT NOT NULL,
    value       REAL NOT NULL,
    detail_json TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS replay_files (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id     TEXT NOT NULL,
    path        TEXT NOT NULL,
    bytes       INTEGER,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS system_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,
    message     TEXT NOT NULL,
    detail_json TEXT,
    created_at  TEXT NOT NULL
);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fallback_game_id(record: dict[str, Any]) -> str:
    """Deterministic id when the caller did not supply one."""
    raw = "|".join(str(record.get(k, "")) for k in
                   ("rules_id", "initial_key", "black_bot", "white_bot", "seed"))
    raw += f"|{len(record.get('moves') or [])}|{record.get('created_at', '')}"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()
    return "g" + digest[:16]


class Database:
    """One writer, many readers.  Not thread-safe across processes by design."""

    def __init__(self, path: Path | str = "data/arena.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), timeout=30.0, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(SCHEMA)

    # ------------------------------------------------------------- plumbing
    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """Immediate transaction: fails fast if another writer holds the lock."""
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return list(self.conn.execute(sql, params))

    def scalar(self, sql: str, params: Sequence[Any] = ()) -> Any:
        row = self.conn.execute(sql, params).fetchone()
        return row[0] if row else None

    # ---------------------------------------------------------------- writes
    def register_bot(self, spec: Any) -> None:
        now = utcnow()
        with self.write() as c:
            c.execute(
                "INSERT INTO bots(id,name,author,strategy,family,official,created_at) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, author=excluded.author, strategy=excluded.strategy, "
                "family=excluded.family, official=excluded.official",
                (spec.id, spec.name, spec.author, spec.strategy, spec.strategy_family,
                 int(spec.official), now),
            )
            c.execute(
                "INSERT INTO bot_versions(id,bot_id,version,language,entry,source_hash,meta_json,active,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "source_hash=excluded.source_hash, meta_json=excluded.meta_json, active=1",
                (spec.versioned_id, spec.id, spec.version, spec.language, spec.entry,
                 spec.source_hash, json.dumps(spec.meta, ensure_ascii=False), 1, now),
            )

    def register_ruleset(self, rules: Any) -> None:
        with self.write() as c:
            c.execute(
                "INSERT INTO rulesets(id,name,mode,size,version,json) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, json=excluded.json",
                (rules.id, rules.name, rules.mode, rules.size, rules.version,
                 json.dumps(rules.to_dict(), ensure_ascii=False)),
            )

    def register_opening(self, opening_id: str, size: int, plies: int, seed: int,
                         key: str, phase: str = "train") -> None:
        with self.write() as c:
            c.execute(
                "INSERT OR IGNORE INTO openings(id,size,plies,seed,key,phase,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (opening_id, size, plies, seed, key, phase, utcnow()),
            )

    def insert_game(self, record: dict[str, Any], *, black_version: str = "",
                    white_version: str = "", opening_id: str = "",
                    tournament_id: str = "", phase: str = "ladder",
                    time_per_move_ms: int = 0, game_id: str | None = None) -> str:
        gid = game_id or fallback_game_id(record)
        with self.write() as c:
            self._insert_game(c, record, gid, black_version, white_version,
                              opening_id, tournament_id, phase, time_per_move_ms)
        return gid

    def insert_games(self, rows: Iterable[tuple[dict[str, Any], dict[str, Any]]]) -> list[str]:
        """Bulk insert: ``rows`` yields (record, meta).  One transaction."""
        ids: list[str] = []
        with self.write() as c:
            for record, meta in rows:
                gid = meta.get("game_id") or fallback_game_id(record)
                self._insert_game(
                    c, record, gid,
                    meta.get("black_version", ""), meta.get("white_version", ""),
                    meta.get("opening_id", ""), meta.get("tournament_id", ""),
                    meta.get("phase", "ladder"), meta.get("time_per_move_ms", 0),
                )
                ids.append(gid)
        return ids

    def _insert_game(self, c: sqlite3.Connection, record: dict[str, Any], gid: str,
                     black_version: str, white_version: str, opening_id: str,
                     tournament_id: str, phase: str, time_per_move_ms: int) -> None:
        c.execute(
            """INSERT OR REPLACE INTO games(
                id,rules_id,size,black_bot,white_bot,black_version,white_version,
                opening_id,initial_key,seed,engine_version,time_per_move_ms,
                moves_json,movers_json,times_json,black_count,white_count,winner,
                reason,violations_json,tournament_id,phase,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (gid, record["rules_id"], record["size"], record["black_bot"], record["white_bot"],
             black_version, white_version, opening_id, record["initial_key"], record["seed"],
             record["engine_version"], time_per_move_ms,
             json.dumps(record["moves"]), json.dumps(record.get("movers") or []),
             json.dumps(record.get("times_ms") or []),
             record["black_count"], record["white_count"], record["winner"],
             record["reason"], json.dumps(record.get("violations") or []),
             tournament_id, phase, record["created_at"]),
        )
        movers = record.get("movers") or []
        times = record.get("times_ms") or []
        size = record["size"]
        for ply, mv in enumerate(record["moves"]):
            c.execute(
                "INSERT OR REPLACE INTO moves(game_id,ply,player,row,col,flipped_json,ms) "
                "VALUES(?,?,?,?,?,?,?)",
                (gid, ply, movers[ply] if ply < len(movers) else 0,
                 mv // size, mv % size, None, times[ply] if ply < len(times) else None),
            )

    def record_tournament(self, tid: str, name: str, rules_id: str, fmt: str,
                          config: dict[str, Any], status: str = "running") -> None:
        with self.write() as c:
            c.execute(
                "INSERT INTO tournaments(id,name,rules_id,format,config_json,status,created_at) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status, "
                "config_json=excluded.config_json",
                (tid, name, rules_id, fmt, json.dumps(config, ensure_ascii=False), status, utcnow()),
            )

    def finish_tournament(self, tid: str) -> None:
        with self.write() as c:
            c.execute("UPDATE tournaments SET status='finished', finished_at=? WHERE id=?",
                      (utcnow(), tid))

    def event(self, kind: str, message: str, detail: dict[str, Any] | None = None) -> None:
        with self.write() as c:
            c.execute(
                "INSERT INTO system_events(kind,message,detail_json,created_at) VALUES(?,?,?,?)",
                (kind, message, json.dumps(detail or {}, ensure_ascii=False), utcnow()),
            )

    def import_jsonl(self, path: Path | str) -> int:
        """Rebuild games from a JSONL archive (used by CI and for reproducibility)."""
        path = Path(path)
        count = 0
        with path.open("r", encoding="utf-8") as fh, self.write() as c:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                g = json.loads(line)
                record = {
                    "rules_id": g["rules_id"],
                    "size": g["size"],
                    "initial_key": g["initial_key"],
                    "black_bot": g["black_bot"],
                    "white_bot": g["white_bot"],
                    "seed": g["seed"],
                    "moves": g.get("moves") or [],
                    "movers": g.get("movers") or [],
                    "times_ms": g.get("times_ms") or [],
                    "black_count": g["black_count"],
                    "white_count": g["white_count"],
                    "winner": g["winner"],
                    "reason": g.get("reason", "normal"),
                    "violations": g.get("violations") or [],
                    "engine_version": g.get("engine_version", "1.0"),
                    "created_at": g.get("created_at") or utcnow(),
                }
                self._insert_game(
                    c, record, g.get("id") or fallback_game_id(record),
                    g.get("black_version", ""), g.get("white_version", ""),
                    g.get("opening_id", ""), g.get("tournament_id", ""),
                    g.get("phase", "ladder"), int(g.get("time_per_move_ms") or 0),
                )
                count += 1
        return count

    # ---------------------------------------------------------------- reads
    def games(self, *, rules_id: str | None = None, limit: int | None = None,
              phase: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM games"
        where, params = [], []
        if rules_id:
            where.append("rules_id=?")
            params.append(rules_id)
        if phase:
            where.append("phase=?")
            params.append(phase)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at, id"
        if limit:
            sql += f" LIMIT {int(limit)}"
        out = []
        for row in self.query(sql, params):
            d = dict(row)
            for src, dst in (("moves_json", "moves"), ("movers_json", "movers"),
                             ("times_json", "times_ms"), ("violations_json", "violations")):
                d[dst] = json.loads(d.pop(src) or "[]")
            out.append(d)
        return out

    def game(self, game_id: str) -> dict[str, Any] | None:
        rows = self.query("SELECT * FROM games WHERE id=?", (game_id,))
        if not rows:
            return None
        d = dict(rows[0])
        for src, dst in (("moves_json", "moves"), ("movers_json", "movers"),
                         ("times_json", "times_ms"), ("violations_json", "violations")):
            d[dst] = json.loads(d.pop(src) or "[]")
        return d

    def counts(self) -> dict[str, int]:
        tables = ("bots", "bot_versions", "games", "tournaments", "openings",
                  "training_runs", "generations", "genomes", "system_events")
        return {t: int(self.scalar(f"SELECT COUNT(*) FROM {t}") or 0) for t in tables}

    # ----------------------------------------------------------- maintenance
    def integrity_check(self) -> list[str]:
        problems: list[str] = []
        row = self.conn.execute("PRAGMA integrity_check").fetchone()
        if row and row[0] != "ok":
            problems.append(f"sqlite integrity_check: {row[0]}")
        fk = self.conn.execute("PRAGMA foreign_key_check").fetchall()
        for r in fk:
            problems.append(f"foreign key violation: {tuple(r)}")
        # a game must have at least one move unless it ended by violation
        bad = self.query(
            "SELECT id FROM games WHERE json_array_length(moves_json)=0 AND reason='normal'"
        )
        for r in bad:
            problems.append(f"game {r['id']} has no moves but a normal termination")
        # winner must be 0, 1 or 2
        for r in self.query("SELECT id, winner FROM games WHERE winner NOT IN (0,1,2)"):
            problems.append(f"game {r['id']} has invalid winner {r['winner']}")
        return problems

    def backup(self, target: Path | str) -> Path:
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            dest = sqlite3.connect(str(target))
            self.conn.backup(dest)
            dest.close()
        return target

    # -------------------------------------------------------------- exports
    def export_jsonl(self, path: Path | str, rules_id: str | None = None) -> int:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        games = self.games(rules_id=rules_id)
        with path.open("w", encoding="utf-8") as fh:
            for g in games:
                fh.write(json.dumps(g, ensure_ascii=False) + "\n")
        return len(games)

    def export_csv(self, path: Path | str, rules_id: str | None = None) -> int:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        games = self.games(rules_id=rules_id)
        cols = ["id", "rules_id", "size", "black_bot", "white_bot", "seed", "black_count",
                "white_count", "winner", "reason", "created_at"]
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            writer.writeheader()
            for g in games:
                writer.writerow(g)
        return len(games)

    def export_json(self, path: Path | str) -> int:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "exported_at": utcnow(),
            "counts": self.counts(),
            "games": self.games(),
            "tournaments": [dict(r) for r in self.query("SELECT * FROM tournaments")],
            "bots": [dict(r) for r in self.query("SELECT * FROM bots")],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(payload["games"])
