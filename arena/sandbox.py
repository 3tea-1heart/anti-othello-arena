"""Constrained execution of untrusted bot processes.

What this actually does
-----------------------
* separate process, no shell, minimal environment
* private temporary working directory (deleted afterwards)
* hard wall-clock deadline per request, enforced by the parent
* stdout line cap (a bot that spams output is killed, not buffered forever)
* stderr tail captured for diagnostics, capped
* Windows: Job Object with process-memory cap, active-process cap, job CPU
  time cap and kill-on-close, so orphan children die with the parent
* POSIX: ``setrlimit`` for CPU, address space, file size and process count,
  plus a new session so the whole group can be killed

What this does **not** do
-------------------------
This is *not* a security boundary against a determined attacker.  A Windows Job
Object or a POSIX rlimit does not stop a kernel exploit, and there is no
network namespace here.  For genuinely untrusted third-party code use the
Docker backend (:class:`DockerBackend`), which needs a working container runtime
with ``--network none``, ``--read-only`` and a non-root user.

Policy in this repository: community submissions are **not** executed
automatically.  ``arena`` refuses to run non-official bots unless the operator
passes ``--allow-untrusted`` (or uses ``--isolation docker``), and the GitHub
workflows never execute pull-request code.
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from .protocol import MAX_LINE_BYTES


class SandboxUnavailable(RuntimeError):
    """Raised when the requested isolation backend is not usable here."""


@dataclass
class SandboxLimits:
    memory_mb: int = 512
    cpu_seconds: int = 120
    wall_seconds: int = 300
    max_processes: int = 8
    max_file_mb: int = 16
    stdout_line_bytes: int = MAX_LINE_BYTES
    stderr_bytes: int = 8 * 1024
    network: bool = False


# --------------------------------------------------------------------------
# Windows Job Object
# --------------------------------------------------------------------------

_JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
_JOB_OBJECT_LIMIT_JOB_TIME = 0x00000004
_JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
_JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200


def _win_job(proc: subprocess.Popen, limits: SandboxLimits) -> Any:
    """Attach ``proc`` to a Job Object with limits.  Returns the job handle."""
    import ctypes
    import ctypes.wintypes as wt

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wt.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wt.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wt.DWORD),
            ("SchedulingClass", wt.DWORD),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise SandboxUnavailable("CreateJobObject failed")

    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    flags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if limits.memory_mb:
        flags |= _JOB_OBJECT_LIMIT_PROCESS_MEMORY | _JOB_OBJECT_LIMIT_JOB_MEMORY
        info.ProcessMemoryLimit = limits.memory_mb * 1024 * 1024
        info.JobMemoryLimit = limits.memory_mb * 1024 * 1024
    if limits.max_processes:
        flags |= _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        info.BasicLimitInformation.ActiveProcessLimit = limits.max_processes
    if limits.cpu_seconds:
        flags |= _JOB_OBJECT_LIMIT_JOB_TIME
        info.BasicLimitInformation.PerJobUserTimeLimit = int(limits.cpu_seconds * 10_000_000)
    info.BasicLimitInformation.LimitFlags = flags

    ok = kernel32.SetInformationJobObject(
        wt.HANDLE(job),
        _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        kernel32.CloseHandle(wt.HANDLE(job))
        raise SandboxUnavailable(
            f"SetInformationJobObject failed (err={ctypes.get_last_error()})"
        )

    handle = getattr(proc, "_handle", None)
    if handle is None:
        kernel32.CloseHandle(wt.HANDLE(job))
        raise SandboxUnavailable("cannot access process handle")
    if not kernel32.AssignProcessToJobObject(wt.HANDLE(job), wt.HANDLE(int(handle))):
        kernel32.CloseHandle(wt.HANDLE(job))
        raise SandboxUnavailable(
            f"AssignProcessToJobObject failed (err={ctypes.get_last_error()})"
        )
    return job


def _win_close_job(job: Any) -> None:
    try:
        import ctypes

        ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(job))
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
# Process wrapper
# --------------------------------------------------------------------------

class SandboxProcess:
    """A bot process with a JSON-lines channel and hard limits."""

    def __init__(
        self,
        cmd: Sequence[str],
        *,
        cwd: str | Path,
        limits: SandboxLimits | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.limits = limits or SandboxLimits()
        self.cmd = list(cmd)
        self.cwd = Path(cwd)
        self._job = None
        self._stderr_buf = bytearray()
        self._stderr_lock = threading.Lock()
        self._lines: queue.Queue[bytes | None] = queue.Queue()
        self._buf = bytearray()
        self._overflow = False
        self._closed = False

        base_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": str(self.cwd),
            "TMP": str(self.cwd),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": str(self.cwd),
        }
        if env:
            base_env.update(env)

        kwargs: dict[str, Any] = {
            "cwd": str(self.cwd),
            "env": base_env,
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "bufsize": 0,
        }
        if os.name == "nt":
            kwargs["creationflags"] = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
            kwargs["preexec_fn"] = _posix_limits(self.limits)

        self.proc = subprocess.Popen(self.cmd, **kwargs)
        if os.name == "nt":
            try:
                self._job = _win_job(self.proc, self.limits)
            except SandboxUnavailable:
                self._job = None  # documented degradation

        threading.Thread(target=self._pump_stdout, daemon=True).start()
        threading.Thread(target=self._pump_stderr, daemon=True).start()

    # ------------------------------------------------------------- pumps
    def _pump_stdout(self) -> None:
        assert self.proc.stdout is not None
        stream = self.proc.stdout
        while True:
            try:
                chunk = stream.read(4096)
            except Exception:  # noqa: BLE001
                break
            if not chunk:
                break
            self._buf.extend(chunk)
            while True:
                nl = self._buf.find(b"\n")
                if nl < 0:
                    break
                line = bytes(self._buf[:nl])
                del self._buf[: nl + 1]
                if len(line) > self.limits.stdout_line_bytes:
                    self._overflow = True
                    self._lines.put(None)
                    return
                self._lines.put(line)
            if len(self._buf) > self.limits.stdout_line_bytes:
                self._overflow = True
                self._lines.put(None)
                return
        self._lines.put(None)

    def _pump_stderr(self) -> None:
        assert self.proc.stderr is not None
        stream = self.proc.stderr
        while True:
            try:
                chunk = stream.read(1024)
            except Exception:  # noqa: BLE001
                break
            if not chunk:
                break
            with self._stderr_lock:
                room = self.limits.stderr_bytes - len(self._stderr_buf)
                if room > 0:
                    self._stderr_buf.extend(chunk[:room])

    # -------------------------------------------------------------- io
    def send(self, line: str) -> None:
        if self.proc.stdin is None or self.proc.poll() is not None:
            raise BrokenPipeError("bot process is not running")
        data = (line + "\n").encode("utf-8")
        if len(data) > 1024 * 1024:
            raise ValueError("outgoing message too large")
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def readline(self, timeout_s: float) -> bytes:
        """Read one line, or raise :class:`TimeoutError` / :class:`EOFError`."""
        deadline = time.monotonic() + max(0.0, timeout_s)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("bot did not answer in time")
            try:
                item = self._lines.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                if self.proc.poll() is not None and self._lines.empty():
                    raise EOFError("bot process exited")
                continue
            if item is None:
                if self._overflow:
                    raise ValueError("stdout line limit exceeded")
                raise EOFError("bot closed stdout")
            return item

    def stderr_tail(self) -> str:
        with self._stderr_lock:
            return self._stderr_buf.decode("utf-8", "replace")

    # ----------------------------------------------------------- control
    def alive(self) -> bool:
        return self.proc.poll() is None

    def kill(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if os.name == "nt":
                if self._job is not None:
                    _win_close_job(self._job)   # kill-on-close takes the tree down
                    self._job = None
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                    check=False,
                )
            else:
                import signal

                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except Exception:  # noqa: BLE001
                    self.proc.kill()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            pass
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            try:
                if stream:
                    stream.close()
            except Exception:  # noqa: BLE001
                pass

    def __enter__(self) -> "SandboxProcess":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.kill()


def _posix_limits(limits: SandboxLimits):  # pragma: no cover - POSIX only
    def _apply() -> None:
        import resource

        if limits.cpu_seconds:
            resource.setrlimit(resource.RLIMIT_CPU, (limits.cpu_seconds, limits.cpu_seconds + 1))
        if limits.memory_mb:
            n = limits.memory_mb * 1024 * 1024
            try:
                resource.setrlimit(resource.RLIMIT_AS, (n, n))
            except (ValueError, OSError):
                pass
        if limits.max_file_mb:
            n = limits.max_file_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_FSIZE, (n, n))
        if limits.max_processes:
            try:
                resource.setrlimit(resource.RLIMIT_NPROC, (limits.max_processes, limits.max_processes))
            except (ValueError, OSError):
                pass
        os.umask(0o077)

    return _apply


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------

class LocalBackend:
    """Subprocess + OS limits.  Adequate for reviewed code, not hostile code."""

    name = "local"

    def __init__(self, limits: SandboxLimits | None = None) -> None:
        self.limits = limits or SandboxLimits()

    def command(self, argv: Sequence[str], workdir: Path) -> list[str]:
        return list(argv)

    def spawn(self, argv: Sequence[str], workdir: Path, env: dict[str, str] | None = None) -> SandboxProcess:
        return SandboxProcess(self.command(argv, workdir), cwd=workdir, limits=self.limits, env=env)


class DockerBackend:
    """Container isolation.  Requires a working ``docker`` CLI."""

    name = "docker"

    def __init__(self, image: str = "anti-othello-bot:latest", limits: SandboxLimits | None = None) -> None:
        if shutil.which("docker") is None:
            raise SandboxUnavailable("docker CLI not found on PATH")
        self.image = image
        self.limits = limits or SandboxLimits(memory_mb=256, cpu_seconds=60)

    def command(self, argv: Sequence[str], workdir: Path) -> list[str]:
        lim = self.limits
        return [
            "docker", "run", "--rm", "-i",
            "--network", "none" if not lim.network else "bridge",
            "--memory", f"{lim.memory_mb}m",
            "--memory-swap", f"{lim.memory_mb}m",
            "--cpus", "1",
            "--pids-limit", str(lim.max_processes),
            "--read-only",
            "--tmpfs", "/tmp:rw,size=16m,noexec",
            "--user", "65534:65534",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "-v", f"{workdir}:/bot:ro",
            "-w", "/bot",
            self.image,
            *argv,
        ]

    def spawn(self, argv: Sequence[str], workdir: Path, env: dict[str, str] | None = None) -> SandboxProcess:
        proc = SandboxProcess.__new__(SandboxProcess)
        # Docker already provides the isolation; skip the Job Object path.
        SandboxProcess.__init__(proc, self.command(argv, workdir), cwd=workdir,
                                limits=self.limits, env=env)
        return proc


def get_backend(name: str = "local", limits: SandboxLimits | None = None):
    if name == "local":
        return LocalBackend(limits)
    if name == "docker":
        return DockerBackend(limits=limits)
    raise ValueError(f"unknown isolation backend '{name}'")


def make_workdir(prefix: str = "arena-bot-") -> Path:
    path = Path(tempfile.mkdtemp(prefix=prefix))
    return path


def cleanup_workdir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
