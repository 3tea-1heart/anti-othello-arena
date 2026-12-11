# Security policy

The full policy, threat model and an honest list of what is *not* protected is in
[`docs/SECURITY.md`](docs/SECURITY.md). This file is the short version.

## The one-paragraph version

Every submitted bot is untrusted code. It is never `import`ed into the referee,
never given credentials, and never executed automatically. The local sandbox
(Windows Job Object / POSIX rlimit, private temp directory, minimal environment,
wall-clock and output limits) constrains resource use but is **not** a security
boundary against a determined attacker. Genuine isolation requires the Docker
backend with `--network none`, a read-only rootfs and a non-root user. Pull-request
CI never executes PR code.

## Supported versions

The `main` branch. There are no maintained release branches.

## Reporting

Open a private security advisory on the repository. Please do not file a public
issue for anything that could be used against a deployment.

Include: the affected component, a reproduction, and what an attacker gains.

## Scope

In scope:

- sandbox escape or resource-limit bypass in `arena/sandbox.py`
- a path that lets a bot influence a recorded result, a rating or a leaderboard
- credential exposure through the backend or the CI workflows
- a way to make the referee accept an illegal move

Out of scope:

- the documented limitations (no network namespace in the local backend, no
  rate limiting on the API, the default development JWT secret)
- denial of service against your own local machine by a bot you chose to run
- anything requiring an already-compromised host

## Default posture

| Situation | Behaviour |
|---|---|
| Official bots | in-process (part of the repo, reviewed) |
| Community bot via CLI | refused without `--allow-untrusted` |
| Community bot via API | refused unless `AOA_ALLOW_UNTRUSTED=1` |
| Uploaded files | quarantined, never executed |
| Pull-request CI | does not run PR code |
