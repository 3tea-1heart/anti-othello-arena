# Deployment

> **中文摘要**：两种模式。模式 A 是已交付的 GitHub 优先低成本方案：仓库 + Pages + PR 投稿 + 小型 CI，网站纯静态。模式 B 是可选独立后端：FastAPI + 队列 + 沙箱，本地可运行，未公开部署。两种模式共用同一份静态前端。

## Mode A — GitHub-first, near-zero cost (shipped)

```
GitHub repository ──► GitHub Actions ──► GitHub Pages
      │                    │
      │                    ├─ run tests (Python + frontend)
      │                    ├─ build the static site
      │                    └─ publish frontend/dist + data
      │
      └─ pull requests = the submission channel
```

### What works without a server

- local two-player games
- games against browser bots
- the full ladder, bot catalogue, replays, analytics, evolution history
- reading the rules, the protocol and the research notes
- generating a submission folder and copying it into a fork

### What does not

- running Python or C++ bots on the page — GitHub Pages serves files, it does not
  execute them
- live human-vs-human play over the network
- accepting a file upload

The site states this on the Play and Submit pages instead of faking it.

### Publishing

`.github/workflows/pages.yml` runs on pushes to `main`:

1. install Python, run `pytest`
2. `python -m arena.cli export` → `frontend/public/data`
3. `npm ci && npm run build` with `VITE_BASE=/<repo-name>/`
4. upload `frontend/dist` as a Pages artefact

One-time setup in the repository settings: **Pages → Source → GitHub Actions**.

The build is deliberately reproducible from the committed database export. If you
prefer not to commit `data/public`, add a step that regenerates it from a
committed JSONL of games.

### Resource discipline

The workflows are bounded: a test job that finishes in minutes, a build job with
a concurrency group that cancels superseded runs, no scheduled jobs, no
long-running compute. Heavy training runs locally and only its results are
committed. GitHub Actions is not used as a game server.

## Mode B — standalone backend (local, not deployed)

```bash
python -m pip install -e ".[backend]"
export AOA_SECRET="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
arena serve --host 127.0.0.1 --port 8000
```

or with Docker:

```bash
docker compose up --build
```

### Endpoints

| Method | Path | Auth |
|---|---|---|
| GET | `/health` | — |
| GET | `/api/meta` | — |
| GET | `/api/leaderboard/{rules_id}` | — |
| GET | `/api/games` · `/api/games/{id}` | — |
| POST | `/api/auth/register` · `/api/auth/token` | — |
| GET | `/api/me` | user |
| POST | `/api/submissions` | user |
| GET | `/api/submissions` | user |
| GET | `/api/admin/submissions` | admin |
| POST | `/api/admin/submissions/{id}/review` | admin |
| POST | `/api/admin/tournament` | admin |
| POST | `/api/admin/train` | admin |
| GET | `/api/admin/jobs` · `/api/admin/workers` | admin |

The first registered user becomes admin.

### Upload handling

- multipart, at most 20 files, 2 MiB total by default
- filename sanitisation: no basename tricks, no dotfiles, allow-listed suffixes
- `bot.json` required, and its declared `entry` must be among the uploaded files
- files land in `data/uploads/<id>/` and the submission is recorded as `pending`

Uploaded code is **never executed** on upload. Approval is a separate, human act.

### Job queue

A `jobs` table plus one worker thread in the API process:

```
POST /api/admin/tournament → enqueue → worker runs arena.tournament.run_jobs
POST /api/admin/train      → enqueue → worker runs evolution.trainer.train
```

The worker refuses to schedule community bots unless `AOA_ALLOW_UNTRUSTED=1`.
That flag is a deliberate speed bump, not a security control.

### Docker Compose

`docker-compose.yml` builds a single image with the API and the built frontend,
mounts `./data` for the database and uploads, and binds to `127.0.0.1:8000` by
default. No paid resource, no cloud account.

### Production hardening (if you ever expose it)

Not done here, and required before public use:

- terminate TLS in front of the API; set a strong `AOA_SECRET`
- put the sandbox on a separate host from the database and from any credentials
- use the Docker backend (`AOA_ISOLATION=docker`) with a non-root user, read-only
  rootfs and `--network none`
- add rate limiting and per-user quotas on uploads and job submission
- move the job queue to a real broker if you need more than one worker
- back up `data/arena.db` on a schedule (`arena db-backup`)
- never mount the Docker socket into the API container

## Static data pipeline

```
data/arena.db  ──arena export──►  frontend/public/data/*.json  ──vite build──►  dist/
```

`arena export` writes:

| File | Contents |
|---|---|
| `meta.json` | counts, rulesets, engine version, generation timestamp |
| `bots.json` | catalogue with aggregate stats |
| `leaderboard.json` | one table per ruleset |
| `games.json` | index of replayable games |
| `replays/<id>.json` | full move list, movers, times |
| `analytics.json` | head-to-head, families, heatmap, curves, non-transitivity |
| `evolution.json` | champion genome, generation history, promotions |

Current size: ~1.2 MB for 1118 games and 240 replays. Replays are capped; raise
`MAX_REPLAYS` in `arena/export.py` if you want more, but watch the repository
size.

## Local development

```bash
# terminal 1 — API
arena serve --reload

# terminal 2 — frontend with hot reload
cd frontend
npm run dev        # http://localhost:5173
```

The dev server reads `frontend/public/data`, so run `arena export` after a
tournament to see fresh numbers.

## Windows notes

- `arena` works from PowerShell, cmd and Git Bash.
- If you build the site from Git Bash, set `MSYS_NO_PATHCONV=1` so `/anti-othello-arena/`
  is not rewritten into a Windows path.
- The sandbox uses a Job Object; `taskkill /T` cleans up child processes.

## Cost

Mode A: repository + Pages are free for public projects. No server, no database
service, no paid API.

Mode B: whatever host you choose. Nothing in this repository provisions one, and
no default configuration reaches the network.
