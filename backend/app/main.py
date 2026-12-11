"""Optional FastAPI backend.

Scope, stated plainly: this is a **local, runnable** server for submission
handling, match scheduling and admin operations.  It is not deployed publicly,
and it refuses to execute community code unless an operator explicitly enables
that after reviewing the sandbox story.

Endpoints
---------
GET  /health
GET  /api/meta
GET  /api/leaderboard/{rules_id}
GET  /api/games            ?rules_id&limit
GET  /api/games/{game_id}
POST /api/auth/register    (first user becomes admin)
POST /api/auth/token
GET  /api/me
POST /api/submissions      (multipart: files + bot.json)
GET  /api/submissions
GET  /api/admin/submissions
POST /api/admin/submissions/{id}/review
POST /api/admin/tournament
POST /api/admin/train
GET  /api/admin/jobs
GET  /api/admin/workers
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from arena.db import Database, utcnow
from arena.rating import leaderboard
from arena.registry import get_registry

from .config import settings
from .security import decode_token, hash_password, issue_token, verify_password

settings.ensure_dirs()

DB_LOCK = threading.Lock()


def db() -> Database:
    return Database(settings.db_path)


# --------------------------------------------------------------------------
# job queue (SQLite-backed, single worker thread)
# --------------------------------------------------------------------------

JOB_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    payload     TEXT NOT NULL,
    status      TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT,
    result      TEXT,
    error       TEXT
);
CREATE TABLE IF NOT EXISTS users (
    username    TEXT PRIMARY KEY,
    password    TEXT NOT NULL,
    is_admin    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
"""


def init_jobs() -> None:
    with sqlite3.connect(settings.db_path) as conn:
        conn.executescript(JOB_SCHEMA)


def enqueue(kind: str, payload: dict[str, Any]) -> str:
    job_id = uuid.uuid4().hex[:12]
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute(
            "INSERT INTO jobs(id,kind,payload,status,created_at) VALUES(?,?,?,?,?)",
            (job_id, kind, json.dumps(payload), "queued", utcnow()),
        )
    return job_id


def _next_job() -> dict[str, Any] | None:
    with sqlite3.connect(settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1"
        ).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE jobs SET status='running', started_at=? WHERE id=?",
            (utcnow(), row["id"]),
        )
        return dict(row)


def _finish(job_id: str, *, result: Any = None, error: str | None = None) -> None:
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute(
            "UPDATE jobs SET status=?, finished_at=?, result=?, error=? WHERE id=?",
            ("failed" if error else "done", utcnow(),
             json.dumps(result) if result is not None else None, error, job_id),
        )


def _run_job(job: dict[str, Any]) -> None:
    payload = json.loads(job["payload"])
    kind = job["kind"]
    if kind == "tournament":
        from arena.tournament import TournamentSpec, build_jobs, run_jobs

        spec = TournamentSpec(**payload)
        with db() as database:
            for s in get_registry(reload=True):
                database.register_bot(s)
            jobs = build_jobs(spec)
            summary = run_jobs(spec, jobs, database, resume=True)
        _finish(job["id"], result=summary)
    elif kind == "train":
        from evolution.trainer import TrainConfig, train

        cfg = TrainConfig(**payload)
        summary = train(cfg, verbose=False)
        _finish(job["id"], result={"best": summary.get("best"),
                                   "generations": summary.get("generations_completed")})
    elif kind == "evaluate":
        from evolution.evaluation import evaluate_candidate

        report = evaluate_candidate(Path(payload["bot"]), **{k: v for k, v in payload.items() if k != "bot"})
        _finish(job["id"], result={"validation": report["validation"]["score_rate"],
                                   "test": report["test"]["score_rate"]})
    else:
        _finish(job["id"], error=f"unknown job kind {kind}")


def worker_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            job = _next_job()
        except Exception:  # noqa: BLE001 - the queue must survive a bad poll
            time.sleep(settings.worker_poll_seconds)
            continue
        if not job:
            stop.wait(settings.worker_poll_seconds)
            continue
        try:
            _run_job(job)
        except Exception as exc:  # noqa: BLE001
            _finish(job["id"], error=f"{type(exc).__name__}: {exc}")


_stop = threading.Event()
_thread: threading.Thread | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _thread
    settings.ensure_dirs()
    init_jobs()
    with Database(settings.db_path) as database:
        for spec in get_registry(reload=True):
            database.register_bot(spec)
    if settings.enable_worker:
        _thread = threading.Thread(target=worker_loop, args=(_stop,), daemon=True)
        _thread.start()
    yield
    _stop.set()
    if _thread:
        _thread.join(timeout=3)


app = FastAPI(title="Anti-Othello Arena API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------
# auth dependencies
# --------------------------------------------------------------------------

from fastapi import Header  # noqa: E402


def require_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    payload = decode_token(authorization.split(" ", 1)[1])
    if not payload:
        raise HTTPException(status_code=401, detail="invalid or expired token")
    return payload


def require_admin(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    if not user.get("adm"):
        raise HTTPException(status_code=403, detail="admin only")
    return user


# --------------------------------------------------------------------------
# public read endpoints
# --------------------------------------------------------------------------

@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "time": utcnow(), "untrusted_execution": settings.allow_untrusted}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    with Database(settings.db_path) as database:
        counts = database.counts()
    return {
        "counts": counts,
        "rulesets": [r.to_dict() for r in __import__("engine.rules", fromlist=["default_rulesets"]).default_rulesets()],
        "allow_untrusted": settings.allow_untrusted,
        "isolation": settings.isolation,
        "generated_at": utcnow(),
    }


@app.get("/api/leaderboard/{rules_id}")
def get_leaderboard(rules_id: str) -> dict[str, Any]:
    with Database(settings.db_path) as database:
        games = database.games(rules_id=rules_id)
    rows = leaderboard(games)
    return {"rules_id": rules_id, "games": len(games), "rows": rows}


@app.get("/api/games")
def list_games(rules_id: str | None = None, limit: int = Query(default=50, le=500)) -> dict[str, Any]:
    with Database(settings.db_path) as database:
        games = database.games(rules_id=rules_id, limit=limit)
    for g in games:
        g.pop("moves", None)
        g.pop("times_ms", None)
        g.pop("movers", None)
    return {"games": games}


@app.get("/api/games/{game_id}")
def get_game(game_id: str) -> dict[str, Any]:
    with Database(settings.db_path) as database:
        game = database.game(game_id)
    if not game:
        raise HTTPException(status_code=404, detail="no such game")
    return game


# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------

class Credentials(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=8, max_length=200)


@app.post("/api/auth/register")
def register(creds: Credentials) -> dict[str, Any]:
    with sqlite3.connect(settings.db_path) as conn:
        n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        is_admin = 1 if n == 0 else 0
        try:
            conn.execute(
                "INSERT INTO users(username,password,is_admin,created_at) VALUES(?,?,?,?)",
                (creds.username, hash_password(creds.password), is_admin, utcnow()),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="username taken")
    return {"username": creds.username, "is_admin": bool(is_admin)}


@app.post("/api/auth/token")
def token(creds: Credentials) -> dict[str, Any]:
    with sqlite3.connect(settings.db_path) as conn:
        row = conn.execute(
            "SELECT password, is_admin FROM users WHERE username=?", (creds.username,)
        ).fetchone()
    if not row or not verify_password(creds.password, row[0]):
        raise HTTPException(status_code=401, detail="bad credentials")
    return {
        "access_token": issue_token(creds.username, is_admin=bool(row[1])),
        "token_type": "bearer",
        "is_admin": bool(row[1]),
    }


@app.get("/api/me")
def me(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    return {"username": user["sub"], "is_admin": bool(user.get("adm"))}


# --------------------------------------------------------------------------
# submissions
# --------------------------------------------------------------------------

def _safe_name(name: str) -> str:
    """Reject anything that is not a plain filename.

    A path separator, a leading dot or a ``..`` segment is rejected outright
    rather than silently reduced to its basename, so an uploader cannot be
    surprised by where their file ended up.
    """
    if not name or "/" in name or "\\" in name or name.startswith(".") or ".." in name:
        raise HTTPException(status_code=400, detail=f"unsafe filename: {name!r}")
    base = Path(name).name
    if base != name:
        raise HTTPException(status_code=400, detail=f"unsafe filename: {name!r}")
    if Path(base).suffix.lower() not in settings.allowed_suffixes:
        raise HTTPException(status_code=400, detail=f"file type not allowed: {base}")
    return base


@app.post("/api/submissions")
async def submit(
    files: list[UploadFile] = File(...),
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    if len(files) > 20:
        raise HTTPException(status_code=400, detail="too many files")
    total = 0
    staged: list[tuple[str, bytes]] = []
    for f in files:
        name = _safe_name(f.filename or "")
        data = await f.read()
        total += len(data)
        if total > settings.max_upload_bytes:
            raise HTTPException(status_code=413, detail="upload too large")
        staged.append((name, data))

    if not any(n == "bot.json" for n, _ in staged):
        raise HTTPException(status_code=400, detail="bot.json is required")

    meta = json.loads(dict(staged)["bot.json"].decode("utf-8"))
    for key in ("id", "name", "author", "version", "language", "entry"):
        if key not in meta:
            raise HTTPException(status_code=400, detail=f"bot.json missing '{key}'")
    if not any(n == meta["entry"] for n, _ in staged):
        raise HTTPException(status_code=400, detail="entry file missing from upload")

    sub_id = uuid.uuid4().hex[:12]
    target = settings.upload_dir / sub_id
    target.mkdir(parents=True, exist_ok=True)
    for name, data in staged:
        (target / name).write_bytes(data)

    with sqlite3.connect(settings.db_path) as conn:
        conn.execute(
            "INSERT INTO submissions(bot_id,version,submitter,status,message,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (meta["id"], str(meta["version"]), user["sub"], "pending",
             f"stored at {sub_id}", utcnow()),
        )
        row_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    return {
        "submission_id": row_id,
        "status": "pending",
        "stored_as": sub_id,
        "note": "Files are quarantined and never executed automatically. "
                "An operator must review them before any match is scheduled.",
    }


@app.get("/api/submissions")
def my_submissions(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    with sqlite3.connect(settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM submissions WHERE submitter=? ORDER BY created_at DESC",
            (user["sub"],),
        ).fetchall()
    return {"submissions": [dict(r) for r in rows]}


@app.get("/api/admin/submissions")
def all_submissions(admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    with sqlite3.connect(settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM submissions ORDER BY created_at DESC").fetchall()
    return {"submissions": [dict(r) for r in rows]}


class ReviewBody(BaseModel):
    decision: str = Field(pattern="^(approve|reject|quarantine)$")
    note: str = ""


@app.post("/api/admin/submissions/{sub_id}/review")
def review(sub_id: int, body: ReviewBody, admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    status = {"approve": "approved", "reject": "rejected", "quarantine": "quarantined"}[body.decision]
    with sqlite3.connect(settings.db_path) as conn:
        cur = conn.execute(
            "UPDATE submissions SET status=?, message=?, reviewed_at=? WHERE id=?",
            (status, body.note, utcnow(), sub_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="no such submission")
    return {"id": sub_id, "status": status}


# --------------------------------------------------------------------------
# admin operations
# --------------------------------------------------------------------------

class TournamentBody(BaseModel):
    name: str = "api tournament"
    rules_id: str = "anti-8"
    bots: list[str]
    format: str = "round-robin"
    opening_count: int = 2
    time_per_move_ms: int = 150
    workers: int = 1
    seed: int = 1


@app.post("/api/admin/tournament")
def start_tournament(body: TournamentBody, admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    if settings.allow_untrusted is False:
        registry = get_registry(reload=True)
        for b in body.bots:
            if b in registry and not registry.get(b).official:
                raise HTTPException(
                    status_code=409,
                    detail=f"'{b}' is community code; set AOA_ALLOW_UNTRUSTED=1 only after reviewing it",
                )
    job = enqueue("tournament", body.model_dump())
    return {"job_id": job, "status": "queued"}


class TrainBody(BaseModel):
    generations: int = 5
    population: int = 10
    games_per_eval: int = 2
    time_per_move_ms: int = 40
    workers: int = 1
    budget_seconds: float = 300
    run_name: str = "api-run"


@app.post("/api/admin/train")
def start_training(body: TrainBody, admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    job = enqueue("train", body.model_dump())
    return {"job_id": job, "status": "queued"}


@app.get("/api/admin/jobs")
def list_jobs(admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    with sqlite3.connect(settings.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 100").fetchall()
    return {"jobs": [dict(r) for r in rows]}


@app.get("/api/admin/workers")
def workers(admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    return {
        "worker_thread_alive": bool(_thread and _thread.is_alive()),
        "isolation": settings.isolation,
        "untrusted_execution": settings.allow_untrusted,
    }
