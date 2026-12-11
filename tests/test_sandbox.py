"""Sandbox tests: process isolation, deadlines, output caps, cleanup."""

from __future__ import annotations

import sys
import textwrap
import time
from pathlib import Path

import pytest

from arena.sandbox import (
    SandboxLimits,
    SandboxProcess,
    cleanup_workdir,
    make_workdir,
)

PY = sys.executable


def run_child(code: str, limits: SandboxLimits | None = None, timeout: float = 6.0):
    workdir = make_workdir("arena-test-")
    proc = SandboxProcess([PY, "-c", textwrap.dedent(code)], cwd=workdir,
                          limits=limits or SandboxLimits(wall_seconds=10))
    return proc, workdir


def test_roundtrip_through_the_channel():
    proc, workdir = run_child(
        """
        import sys
        print('{"type":"hello","protocol":1}', flush=True)
        for line in sys.stdin:
            line = line.strip()
            if line:
                print('{"echo":' + repr(line).replace("'", '"') + '}', flush=True)
        """
    )
    try:
        assert b"hello" in proc.readline(3)
        proc.send('{"type":"move","row":1,"col":2}')
        reply = proc.readline(3)
        assert b"move" in reply
    finally:
        proc.kill()
        cleanup_workdir(workdir)


def test_deadline_is_enforced():
    proc, workdir = run_child(
        """
        import time
        time.sleep(30)
        """
    )
    try:
        t0 = time.perf_counter()
        with pytest.raises(TimeoutError):
            proc.readline(0.5)
        assert time.perf_counter() - t0 < 3
    finally:
        proc.kill()
        cleanup_workdir(workdir)


def test_output_flood_is_cut_off():
    proc, workdir = run_child(
        """
        import sys
        while True:
            sys.stdout.write('x' * 100000)
            sys.stdout.flush()
        """,
        limits=SandboxLimits(wall_seconds=10, stdout_line_bytes=1024),
    )
    try:
        with pytest.raises((ValueError, EOFError)):
            proc.readline(5)
    finally:
        proc.kill()
        cleanup_workdir(workdir)


def test_stderr_is_captured_and_capped():
    proc, workdir = run_child(
        """
        import sys
        sys.stderr.write('E' * 50000)
        sys.stderr.flush()
        print('{"type":"ready"}', flush=True)
        import time
        time.sleep(1)
        """,
        limits=SandboxLimits(wall_seconds=10, stderr_bytes=512),
    )
    try:
        proc.readline(3)
        time.sleep(0.2)
        tail = proc.stderr_tail()
        assert tail.startswith("E")
        assert len(tail) <= 512
    finally:
        proc.kill()
        cleanup_workdir(workdir)


def test_kill_stops_the_process():
    proc, workdir = run_child(
        """
        import time
        while True:
            time.sleep(0.05)
        """
    )
    try:
        assert proc.alive()
        proc.kill()
        time.sleep(0.3)
        assert not proc.alive()
    finally:
        cleanup_workdir(workdir)


def test_broken_pipe_when_child_exits():
    proc, workdir = run_child("pass")
    try:
        time.sleep(0.4)
        with pytest.raises(BrokenPipeError):
            proc.send('{"type":"move"}')
    finally:
        proc.kill()
        cleanup_workdir(workdir)


def test_workdir_is_private_and_removable():
    workdir = make_workdir("arena-test-")
    try:
        assert workdir.exists()
        (workdir / "scratch.txt").write_text("x")
    finally:
        cleanup_workdir(workdir)
    assert not workdir.exists()


def test_child_cannot_see_the_repository_environment():
    """The child gets a minimal environment, not the parent's secrets."""
    import os

    os.environ["AOA_TEST_SECRET"] = "must-not-leak"
    proc, workdir = run_child(
        """
        import os, json
        print(json.dumps({"leak": os.environ.get("AOA_TEST_SECRET")}), flush=True)
        """
    )
    try:
        line = proc.readline(3).decode()
        assert "must-not-leak" not in line
    finally:
        proc.kill()
        cleanup_workdir(workdir)
        os.environ.pop("AOA_TEST_SECRET", None)
