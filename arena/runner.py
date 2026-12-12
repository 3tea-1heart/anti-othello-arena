"""The referee: plays one game and produces an authoritative record.

Nothing a bot reports is trusted.  The referee owns the position, the clock,
legality checks, the final score and the violation log.
"""

from __future__ import annotations

import sys

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from engine.core import BLACK, WHITE, GameRecord, Position
from engine.rules import RuleSet, build_initial, decide, objective_payload
from engine import ENGINE_VERSION

from . import protocol as proto
from .botapi import BotBase, BotState, GameContext, Violation
from .registry import BotSpec
from .sandbox import SandboxProcess, make_workdir, cleanup_workdir


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------
# Players
# --------------------------------------------------------------------------

class Player:
    """Uniform interface for in-process and external bots."""

    name: str = "?"
    version: str = "0"

    def start(self, ctx: GameContext) -> None: ...
    def choose(self, state: BotState) -> int: ...
    def finish(self, result: dict[str, Any]) -> None: ...
    def close(self) -> None: ...


class InProcessPlayer(Player):
    """Runs a trusted Python bot object in this process."""

    def __init__(self, bot: BotBase, name: str, version: str = "0",
                 hard_cap_factor: float = 3.0) -> None:
        self.bot = bot
        self.name = name
        self.version = version
        self.hard_cap_factor = hard_cap_factor

    def start(self, ctx: GameContext) -> None:
        try:
            self.bot.begin(ctx)
        except Exception as exc:  # noqa: BLE001
            raise Violation("crash", f"begin() failed: {exc}") from exc

    def choose(self, state: BotState) -> int:
        t0 = time.perf_counter()
        try:
            mv = self.bot.choose(state)
        except Violation:
            raise
        except Exception as exc:  # noqa: BLE001
            raise Violation("crash", f"choose() raised {type(exc).__name__}: {exc}") from exc
        elapsed = (time.perf_counter() - t0) * 1000.0
        if elapsed > state.move_ms * self.hard_cap_factor + 250:
            raise Violation("timeout", f"{elapsed:.0f}ms > hard cap for {state.move_ms}ms budget")
        if not isinstance(mv, int):
            raise Violation("protocol", f"choose() returned {type(mv).__name__}, expected int")
        return mv

    def finish(self, result: dict[str, Any]) -> None:
        try:
            self.bot.end(result)
        except Exception:  # noqa: BLE001 - a broken end() must not corrupt the record
            pass


class SubprocessPlayer(Player):
    """Talks the JSON-lines protocol to an external process."""

    def __init__(
        self,
        spec: BotSpec,
        *,
        backend: Any,
        grace_ms: int = 400,
        debug: bool = False,
    ) -> None:
        self.spec = spec
        self.backend = backend
        self.grace_ms = grace_ms
        self.debug = debug
        self.name = spec.name
        self.version = spec.version
        self.proc: SandboxProcess | None = None
        self.workdir: Path | None = None
        self._stderr = ""

    # ------------------------------------------------------------- helpers
    def _argv(self) -> list[str]:
        run = self.spec.meta.get("run")
        if run:
            return [str(x) for x in run]
        lang = self.spec.language
        entry = self.spec.entry
        if getattr(self.backend, "name", None) == "local":
            entry = str((self.spec.path / entry).resolve())
        if lang == "python":
            return [sys.executable if getattr(self.backend, "name", None) == "local" else "python", entry]
        if lang in ("cpp", "rust", "go", "java", "binary"):
            return [entry]
        raise ValueError(f"cannot infer launch command for {lang}")

    def _send(self, msg: dict[str, Any]) -> None:
        assert self.proc is not None
        self.proc.send(proto.encode(msg))

    def _recv(self, timeout_ms: int) -> dict[str, Any]:
        assert self.proc is not None
        try:
            raw = self.proc.readline(timeout_ms / 1000.0)
        except TimeoutError as exc:
            self._stderr = self.proc.stderr_tail()
            raise Violation("timeout", f"no reply within {timeout_ms}ms") from exc
        except EOFError as exc:
            self._stderr = self.proc.stderr_tail()
            raise Violation("crash", f"process ended: {self._stderr[-400:]}") from exc
        except ValueError as exc:
            raise Violation("protocol", str(exc)) from exc
        try:
            return proto.decode(raw.decode("utf-8", "replace"))
        except proto.ProtocolError as exc:
            raise Violation("protocol", str(exc)) from exc

    # ------------------------------------------------------------ lifecycle
    def start(self, ctx: GameContext) -> None:
        self.workdir = make_workdir(f"arena-{self.spec.id}-")
        argv = self._argv()
        try:
            self.proc = self.backend.spawn(argv, self.workdir)
        except Exception as exc:  # noqa: BLE001
            cleanup_workdir(self.workdir)
            raise Violation("crash", f"failed to launch: {exc}") from exc

        self._send(proto.hello_message(self.spec.name, self.spec.version, bot_id=self.spec.id))
        hello = self._recv(max(5000, ctx.move_ms * 2))
        if hello.get("type") not in (proto.HELLO, proto.READY):
            raise Violation("protocol", f"expected hello, got {hello.get('type')!r}")
        if int(hello.get("protocol", 0)) != proto.PROTOCOL_VERSION:
            raise Violation(
                "protocol",
                f"protocol version {hello.get('protocol')} != {proto.PROTOCOL_VERSION}",
            )

        self._send({
            "type": proto.INIT,
            "game_id": ctx.game_id,
            "you": ctx.you,
            "rules": ctx.rules,
            "size": ctx.size,
            "budget": {"move_ms": ctx.move_ms, "total_ms": ctx.total_ms},
            "seed": ctx.seed,
            "opponent": ctx.opponent_name,
            "protocol": proto.PROTOCOL_VERSION,
        })
        ready = self._recv(max(5000, ctx.move_ms * 2))
        if ready.get("type") != proto.READY:
            raise Violation("protocol", f"expected ready, got {ready.get('type')!r}")

    def choose(self, state: BotState) -> int:
        legal_rc = state.legal_rc()
        msg = proto.state_payload(
            game_id=state.game_id,
            rules=state.rules,
            size=state.size,
            cells=state.position.cells,
            you=state.you,
            to_move=state.position.to_move,
            move_no=state.move_no,
            legal=legal_rc,
            budget_move_ms=state.move_ms,
            budget_total_ms=state.total_ms,
            remaining_ms=state.remaining_ms,
            objective=state.objective,
            history=[dict(h) for h in state.history],
            seed=state.seed,
        )
        t0 = time.perf_counter()
        self._send(msg)
        reply = self._recv(state.move_ms + self.grace_ms)
        elapsed = (time.perf_counter() - t0) * 1000.0
        if reply.get("type") != proto.MOVE:
            raise Violation("protocol", f"expected move, got {reply.get('type')!r}")
        try:
            row, col = proto.parse_move(reply, state.size)
        except proto.ProtocolError as exc:
            raise Violation("protocol", str(exc)) from exc
        if not (0 <= row < state.size and 0 <= col < state.size):
            raise Violation("illegal", f"({row},{col}) off board")
        return row * state.size + col

    def finish(self, result: dict[str, Any]) -> None:
        if self.proc is None:
            return
        try:
            self._send({"type": proto.END, "result": result})
            self._recv(1500)
        except Exception:  # noqa: BLE001 - the game is already decided
            pass
        finally:
            self.proc.kill()
            if self.workdir:
                cleanup_workdir(self.workdir)
            self.proc = None

    def close(self) -> None:
        if self.proc is not None:
            self.proc.kill()
            if self.workdir:
                cleanup_workdir(self.workdir)
            self.proc = None

    def diagnostics(self) -> str:
        return self._stderr


# --------------------------------------------------------------------------
# Game configuration and loop
# --------------------------------------------------------------------------

@dataclass
class MatchConfig:
    rules: RuleSet
    seed: int = 0
    opening: Position | None = None
    game_id: str = ""
    max_plies: int = 0
    record_history: bool = True

    def resolved_opening(self) -> Position:
        return self.opening if self.opening is not None else build_initial(self.rules)

    def resolved_max_plies(self) -> int:
        size = self.rules.size
        return self.max_plies or size * size + 4


def play_game(
    black: Player,
    white: Player,
    config: MatchConfig,
) -> tuple[GameRecord, dict[str, Any]]:
    """Play one game.  Returns the record plus a diagnostics dict."""
    rules = config.rules
    pos = config.resolved_opening()
    game_id = config.game_id or uuid.uuid4().hex[:12]
    seed = config.seed

    remaining = {BLACK: rules.time_total_ms, WHITE: rules.time_total_ms}
    history: list[dict[str, Any]] = []
    moves: list[int] = []
    movers: list[int] = []
    times: list[float] = []
    violation: str | None = None
    offender: int | None = None
    diag: dict[str, Any] = {"game_id": game_id, "violation_detail": ""}

    players = {BLACK: black, WHITE: white}
    ctx_base = dict(
        game_id=game_id,
        rules=rules.to_dict(),
        size=rules.size,
        move_ms=rules.time_per_move_ms,
        total_ms=rules.time_total_ms,
        seed=seed,
    )
    for color, player in players.items():
        try:
            player.start(GameContext(you=color, opponent_name=players[3 - color].name, **ctx_base))
        except Violation as exc:
            violation, offender = exc.kind, color
            diag["violation_detail"] = f"start: {exc.detail}"
            break
        except Exception as exc:  # noqa: BLE001
            violation, offender = "crash", color
            diag["violation_detail"] = f"start: {exc}"
            break

    if violation is None:
        for ply in range(config.resolved_max_plies()):
            if pos.is_terminal():
                break
            legal = pos.legal_moves()
            if not legal:
                break
            side = pos.to_move
            player = players[side]
            budget = min(rules.time_per_move_ms, max(1, remaining[side]))
            state = BotState(
                position=pos,
                you=side,
                legal=tuple(legal),
                move_ms=budget,
                total_ms=rules.time_total_ms,
                remaining_ms=remaining[side],
                objective=objective_payload(rules, side, pos),
                move_no=pos.move_no,
                seed=seed,
                history=tuple(history) if config.record_history else (),
                rules=rules.to_dict(),
                game_id=game_id,
            )
            t0 = time.perf_counter()
            try:
                mv = player.choose(state)
            except Violation as exc:
                violation, offender = exc.kind, side
                diag["violation_detail"] = f"ply {ply}: {exc.detail}"
                break
            except Exception as exc:  # noqa: BLE001
                violation, offender = "crash", side
                diag["violation_detail"] = f"ply {ply}: {exc}"
                break
            elapsed = (time.perf_counter() - t0) * 1000.0
            times.append(elapsed)
            remaining[side] = max(0, remaining[side] - int(elapsed))

            if mv not in legal:
                violation, offender = "illegal", side
                diag["violation_detail"] = f"ply {ply}: move {mv} not in legal set"
                break
            if remaining[side] <= 0:
                violation, offender = "timeout", side
                diag["violation_detail"] = f"ply {ply}: total time budget exhausted"
                break

            row, col = divmod(mv, rules.size)
            nxt, flipped = pos.play(mv)
            moves.append(mv)
            movers.append(side)
            history.append({
                "ply": ply,
                "player": side,
                "row": row,
                "col": col,
                "flipped": [list(divmod(f, rules.size)) for f in flipped],
                "ms": round(elapsed, 2),
            })
            pos = nxt

    outcome = decide(
        pos,
        rules,
        violation=violation,
        offender=offender,
        reason="normal",
    )
    black_count, white_count = pos.counts()
    record = GameRecord(
        rules_id=rules.id,
        size=rules.size,
        initial_key=config.resolved_opening().to_key(),
        black_bot=black.name,
        white_bot=white.name,
        seed=seed,
        moves=moves,
        movers=movers,
        times_ms=times,
        final_key=pos.to_key(),
        black_count=black_count,
        white_count=white_count,
        winner=outcome.winner,
        reason=outcome.reason,
        violations=outcome.violations,
        engine_version=ENGINE_VERSION,
        created_at=now_iso(),
    )
    diag["outcome"] = outcome.to_dict()
    diag["plies"] = len(moves)
    diag["black_stderr"] = getattr(black, "diagnostics", lambda: "")()
    diag["white_stderr"] = getattr(white, "diagnostics", lambda: "")()

    result_payload = {
        "winner": outcome.winner,
        "reason": outcome.reason,
        "black": black_count,
        "white": white_count,
        "objective": outcome.objective,
        "moves": len(moves),
    }
    for player in players.values():
        try:
            player.finish(result_payload)
        except Exception:  # noqa: BLE001
            pass
    return record, diag


# --------------------------------------------------------------------------
# Helpers used by the tournament layer
# --------------------------------------------------------------------------

def player_from_spec(
    spec: BotSpec,
    *,
    backend: Any = None,
    allow_untrusted: bool = False,
) -> Player:
    """Build the right kind of player for a spec, enforcing the trust policy."""
    from .registry import get_registry

    if spec.language == "python" and spec.official:
        reg = get_registry()
        bot = reg.load_instance(spec.id)
        return InProcessPlayer(bot, spec.name, spec.version)

    if not spec.official and not allow_untrusted:
        raise PermissionError(
            f"bot '{spec.id}' is community code and is not executed automatically. "
            "Review it, then pass --allow-untrusted (local backend) or --isolation docker."
        )
    if backend is None:
        from .sandbox import get_backend

        backend = get_backend("local")
    return SubprocessPlayer(spec, backend=backend)


def save_record(record: GameRecord, directory: Path | str) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record.created_at.replace(':', '')}-{uuid.uuid4().hex[:6]}.json"
    path.write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")
    return path
