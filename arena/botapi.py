"""In-process bot API.

Official and trusted bots run inside the referee process for speed.  Untrusted
community code never uses this path — see :mod:`arena.sandbox`.

A bot implements three methods::

    class BotImpl(BotBase):
        def begin(self, ctx): ...            # optional
        def choose(self, state): return idx  # required, flat board index
        def end(self, result): ...           # optional
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, Sequence

from engine.core import BLACK, WHITE, Position


class Violation(Exception):
    """Raised when a bot breaks the rules.  Always a loss for that bot."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind          # timeout | illegal | crash | protocol | forfeit
        self.detail = detail


@dataclass(frozen=True)
class BotState:
    """Everything a bot is allowed to know for one decision."""

    position: Position
    you: int                       # BLACK or WHITE
    legal: tuple[int, ...]         # flat indices, never empty
    move_ms: int
    total_ms: int
    remaining_ms: int
    objective: dict[str, Any]
    move_no: int
    seed: int
    history: tuple[dict[str, Any], ...] = ()
    rules: dict[str, Any] = field(default_factory=dict)
    game_id: str = ""

    # convenience -----------------------------------------------------------
    @property
    def size(self) -> int:
        return self.position.size

    def opponent(self) -> int:
        return WHITE if self.you == BLACK else BLACK

    def own_count(self) -> int:
        b, w = self.position.counts()
        return b if self.you == BLACK else w

    def opp_count(self) -> int:
        b, w = self.position.counts()
        return w if self.you == BLACK else b

    def legal_rc(self) -> list[tuple[int, int]]:
        return [divmod(i, self.size) for i in self.legal]


@dataclass(frozen=True)
class GameContext:
    game_id: str
    you: int
    rules: dict[str, Any]
    size: int
    move_ms: int
    total_ms: int
    seed: int
    opponent_name: str = ""


class BotLike(Protocol):  # pragma: no cover - structural typing only
    def choose(self, state: BotState) -> int: ...


class BotBase:
    """Convenience base class.  Subclass and implement :meth:`choose`."""

    #: filled in by the registry from bot.json
    meta: dict[str, Any] = {}

    def begin(self, ctx: GameContext) -> None:  # noqa: D401
        """Called once before the first move."""

    def choose(self, state: BotState) -> int:  # pragma: no cover - abstract
        raise NotImplementedError

    def end(self, result: dict[str, Any]) -> None:
        """Called once after the game, including after a loss by violation."""

    # ------------------------------------------------------------------ util
    @staticmethod
    def pick(legal: Sequence[int], seed: int = 0) -> int:
        import random

        return legal[random.Random(seed).randrange(len(legal))]


class RandomBot(BotBase):
    """Reference in-process bot used by tests and smoke runs."""

    def choose(self, state: BotState) -> int:
        import random

        rng = random.Random((state.seed, state.move_no, state.you).__hash__())
        return state.legal[rng.randrange(len(state.legal))]


class ScriptedBot(BotBase):
    """Plays a fixed list of flat indices — used to test the referee."""

    def __init__(self, script: Sequence[int]) -> None:
        self.script = list(script)
        self.i = 0

    def choose(self, state: BotState) -> int:
        if self.i >= len(self.script):
            raise Violation("illegal", "script exhausted")
        mv = self.script[self.i]
        self.i += 1
        return mv
