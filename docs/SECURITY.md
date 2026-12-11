# Security

> **中文摘要**：所有玩家程序都是不可信代码。默认不自动执行社区提交。本地沙箱（Windows Job Object / POSIX rlimit）不是对抗坚定攻击者的安全边界；真正运行不可信代码需要 Docker 后端。CI 绝不执行 PR 中的代码。

## Threat model

We assume a submitted bot may:

- loop forever, or sleep for hours
- allocate memory until the machine swaps
- spawn processes until the PID table is full
- print gigabytes to stdout
- crash the interpreter, or exit at a convenient moment
- attempt to read files outside its working directory
- attempt to open a network connection
- attempt to fake a result

We do **not** assume the operator is running hostile code from strangers without
review. That is the policy decision this document is about.

## What is actually enforced

### Process boundary

Community and non-Python bots run in a separate process. They are never
`import`ed into the referee. The Python SDK is a *convenience* for trusted code;
the subprocess path is the isolation path.

### Filesystem

- private temporary working directory, created per process, deleted afterwards
- the repository is not mounted, `cwd` is the temp dir
- no credentials are placed in the environment (see below)
- the Docker backend additionally mounts the bot directory read-only and uses
  `--read-only` for the rootfs with a small `noexec` tmpfs

### Environment

The child gets a minimal environment: `PATH`, `SYSTEMROOT`, `TEMP`/`TMP` pointing
inside the temp dir, `PYTHONIOENCODING`, `PYTHONUNBUFFERED`,
`PYTHONDONTWRITEBYTECODE`, `HOME` inside the temp dir. Nothing else is inherited.
`tests/test_sandbox.py::test_child_cannot_see_the_repository_environment` pins
this.

### Time

- per-move deadline, enforced by the parent's read timeout
- total clock per side
- Windows: Job Object CPU time limit (job is terminated on expiry)
- POSIX: `RLIMIT_CPU`
- `kill()` closes the Job Object (kill-on-close takes the whole tree) and falls
  back to `taskkill /T` / `killpg`

### Memory and processes

- Windows Job Object: `ProcessMemoryLimit`, `JobMemoryLimit`,
  `ActiveProcessLimit`
- POSIX: `RLIMIT_AS`, `RLIMIT_NPROC`
- Docker: `--memory`, `--memory-swap`, `--pids-limit`

### Output

- one line over 64 KiB → the process is killed and the game is lost
- stderr is kept only as a capped tail (8 KiB) for diagnostics
- outgoing messages are capped at 1 MiB

### Network

- `local` backend: **not blocked**. There is no network namespace. This is a real
  limitation and is stated as such.
- `docker` backend: `--network none`.

## What is not enforced

Being precise matters more than sounding safe.

1. **A local sandbox is not a security boundary.** A Job Object or an rlimit
   constrains resource use; it does not stop a kernel exploit, a sandbox escape,
   or a determined attacker with local code execution.
2. **No syscall filtering.** There is no seccomp profile in the local backend.
3. **No filesystem namespace** in the local backend. A bot running as your user
   can read files your user can read. Only the Docker backend isolates this.
4. **No protection against a malicious bot reading other bots' data** beyond the
   fact that each gets its own temp directory and no shared paths.
5. **Static review is not a proof of safety.** Reviewing source code reduces risk;
   it does not eliminate it.

Therefore: **if you cannot provide container isolation, only evaluate bots you
have reviewed, and keep automatic execution of unreviewed code switched off.**
That is the default in this repository.

## Policy in this repository

| Situation | Behaviour |
|---|---|
| Official Python bots | run in-process (trusted, part of the repo) |
| Community bot, `arena play` | refused unless `--allow-untrusted` |
| Community bot, Docker backend | allowed with `--isolation docker` |
| Community bot via API | refused unless `AOA_ALLOW_UNTRUSTED=1` |
| Pull-request CI | never executes PR code |
| Uploaded file | stored quarantined, never executed |

## GitHub Actions

The workflows follow a strict separation:

- **test / build** — runs on `push` and `pull_request`, but only executes code
  from the base branch plus the *test suite*. It never runs a submitted bot.
- **publish** — runs on `push` to `main` only, needs `pages: write` and
  `id-token: write`, and consumes artefacts produced by the build job.
- No `pull_request_target` workflow that checks out and runs PR code. That
  pattern is a well-known credential-leak vector and is deliberately absent.
- Job-level `permissions:` are minimal; the default token is read-only except in
  the publish job.
- `concurrency` groups cancel superseded runs so a burst of pushes cannot burn
  the quota.

## If you enable public submissions

Checklist before flipping the switch:

- [ ] Docker backend with `--network none`, non-root, read-only rootfs
- [ ] the sandbox host holds no credentials and no database
- [ ] the database is on a different host from the executor
- [ ] uploads are size-capped, suffix-allow-listed and stored outside the web root
- [ ] a human reviews each submission before its first match
- [ ] per-user quotas and rate limits on uploads and job submission
- [ ] `arena db-backup` on a schedule, tested restore
- [ ] logs are kept for every executed bot, with the exact source hash

## Reporting a vulnerability

Open a private security advisory on the repository, or email the maintainer
listed in `bot.json` files. Please do not open a public issue for an
exploit that could be used against a deployment.

## Known weaknesses in this codebase

Listed on purpose, because a security document that claims none is not credible:

- the local sandbox does not block network access
- the API has no rate limiting
- JWT secret defaults to a development value if `AOA_SECRET` is unset
- the job worker is a single thread inside the API process; a runaway job can
  starve request handling
- uploads are not scanned; the allow-list is a filename check, not a content check
- there is no audit log beyond `system_events` in the database
