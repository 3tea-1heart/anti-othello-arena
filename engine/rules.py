"""Rulesets, objectives and authoritative outcome calculation.

The engine never trusts a bot's opinion about the score.  Everything here is
computed from the final position plus the referee's own violation log.

Objectives
----------
``anti``      fewer own discs wins (the official Anti-Othello rule)
``standard``  more own discs wins (classic Othello, kept for comparison)
``exact``     closest to a per-player target disc count wins

Termination reasons
-------------------
``normal``    board full or neither side can move
``timeout``   a bot exceeded its clock
``illegal``   a bot returned a move that was not legal
``crash``     the bot process died / protocol broke
``protocol``  malformed message
``forfeit``   explicit resignation

A violation is always a *loss* for the offending side, independent of disc
counts.  This is what stops a bot from "winning" by deliberately crashing: in
anti-Othello a crash would otherwise hand it a low disc count.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .core import BLACK, WHITE, Position, opponent

OBJECTIVES = ("anti", "standard", "exact")

#: reasons that are decided by the board rather than by a violation
BOARD_REASONS = ("normal", "no_moves")


@dataclass(frozen=True)
class RuleSet:
    """Immutable rule definition.  ``id`` is what leaderboards are keyed on."""

    id: str
    name: str
    mode: str = "anti"          # anti | standard | exact | switch | hidden | custom
    size: int = 8
    initial: str = "classic"    # classic | empty | custom
    initial_key: str | None = None
    obstacles: tuple[int, ...] = ()
    switches: tuple[tuple[int, str], ...] = ()   # (ply, objective) for switch mode
    targets: tuple[tuple[int, int], ...] = ()    # ((player, target), ...) for exact
    hidden_goals: tuple[tuple[int, str], ...] = ()
    time_per_move_ms: int = 1000
    time_total_ms: int = 120_000
    version: str = "1.0"
    notes: str = ""
    ranked: bool = True

    # ------------------------------------------------------------- helpers
    def target_for(self, player: int) -> int | None:
        for p, t in self.targets:
            if p == player:
                return t
        return None

    def hidden_goal_for(self, player: int) -> str | None:
        for p, g in self.hidden_goals:
            if p == player:
                return g
        return None

    def objective_at(self, ply: int) -> str:
        """Objective in force after ``ply`` moves (switch mode aware)."""
        if self.mode == "switch":
            current = "standard"
            for at, obj in self.switches:
                if ply >= at:
                    current = obj
            return current
        if self.mode == "standard":
            return "standard"
        if self.mode == "exact":
            return "exact"
        if self.mode == "hidden":
            return "hidden"
        return "anti"

    def public_objective(self) -> str:
        """What the public leaderboard treats this mode as."""
        if self.mode == "switch":
            return self.switches[-1][1] if self.switches else "anti"
        if self.mode == "hidden":
            return "hidden"
        if self.mode == "exact":
            return "exact"
        return self.mode if self.mode in OBJECTIVES else "anti"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "size": self.size,
            "initial": self.initial,
            "initial_key": self.initial_key,
            "obstacles": list(self.obstacles),
            "switches": [list(s) for s in self.switches],
            "targets": [list(t) for t in self.targets],
            "hidden_goals": [list(h) for h in self.hidden_goals],
            "time_per_move_ms": self.time_per_move_ms,
            "time_total_ms": self.time_total_ms,
            "version": self.version,
            "notes": self.notes,
            "ranked": self.ranked,
        }

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "RuleSet":
        return RuleSet(
            id=d["id"],
            name=d["name"],
            mode=d.get("mode", "anti"),
            size=int(d.get("size", 8)),
            initial=d.get("initial", "classic"),
            initial_key=d.get("initial_key"),
            obstacles=tuple(d.get("obstacles", ())),
            switches=tuple(tuple(s) for s in d.get("switches", ())),
            targets=tuple(tuple(t) for t in d.get("targets", ())),
            hidden_goals=tuple(tuple(h) for h in d.get("hidden_goals", ())),
            time_per_move_ms=int(d.get("time_per_move_ms", 1000)),
            time_total_ms=int(d.get("time_total_ms", 120_000)),
            version=d.get("version", "1.0"),
            notes=d.get("notes", ""),
            ranked=bool(d.get("ranked", True)),
        )


@dataclass
class Outcome:
    winner: int              # 0 draw, BLACK, WHITE
    reason: str
    black: int
    white: int
    objective: str
    detail: str = ""
    violations: list[str] = field(default_factory=list)

    def loser(self) -> int:
        return 0 if self.winner == 0 else opponent(self.winner)

    def to_dict(self) -> dict[str, Any]:
        return {
            "winner": self.winner,
            "reason": self.reason,
            "black": self.black,
            "white": self.white,
            "objective": self.objective,
            "detail": self.detail,
            "violations": list(self.violations),
        }


# --------------------------------------------------------------------------
# Default rulesets.  These are the shipped, versioned competition ladders.
# --------------------------------------------------------------------------

def default_rulesets() -> list[RuleSet]:
    rs: list[RuleSet] = [
        RuleSet(
            id="anti-8",
            name="Anti-Othello 8x8",
            mode="anti",
            size=8,
            time_per_move_ms=1000,
            version="1.0",
            notes="Official ranked ladder. Fewest discs wins.",
        ),
        RuleSet(
            id="anti-6",
            name="Anti-Othello 6x6",
            mode="anti",
            size=6,
            time_per_move_ms=700,
            version="1.0",
            notes="Small board, exact solving is feasible.",
        ),
        RuleSet(
            id="anti-4",
            name="Anti-Othello 4x4",
            mode="anti",
            size=4,
            time_per_move_ms=400,
            version="1.0",
            notes="Tiny board used for exhaustive game-tree research.",
        ),
        RuleSet(
            id="anti-10",
            name="Anti-Othello 10x10",
            mode="anti",
            size=10,
            time_per_move_ms=1200,
            version="1.0",
            notes="Large board, separate ladder.",
        ),
        RuleSet(
            id="anti-12",
            name="Anti-Othello 12x12",
            mode="anti",
            size=12,
            time_per_move_ms=1500,
            version="1.0",
            notes="Large board, separate ladder.",
        ),
        RuleSet(
            id="standard-8",
            name="Standard Othello 8x8",
            mode="standard",
            size=8,
            time_per_move_ms=1000,
            version="1.0",
            notes="Control experiment: most discs wins.",
        ),
        RuleSet(
            id="anti-switch-8",
            name="Objective Switch 8x8",
            mode="switch",
            size=8,
            switches=((30, "standard"), (44, "anti")),
            time_per_move_ms=1000,
            version="1.0",
            notes="Standard scoring until ply 30, then anti after ply 44.",
        ),
        RuleSet(
            id="anti-exact-8",
            name="Exact Target 8x8",
            mode="exact",
            size=8,
            targets=((BLACK, 16), (WHITE, 16)),
            time_per_move_ms=1000,
            version="1.0",
            notes="Both sides aim for exactly 16 discs.",
            ranked=False,
        ),
        RuleSet(
            id="anti-hidden-8",
            name="Hidden Objective 8x8",
            mode="hidden",
            size=8,
            hidden_goals=((BLACK, "anti"), (WHITE, "standard")),
            time_per_move_ms=1000,
            version="1.0",
            notes="Private objectives; experimental, never ranked.",
            ranked=False,
        ),
    ]
    return rs


def build_initial(rules: RuleSet) -> Position:
    """Create the starting position for a ruleset."""
    if rules.initial_key:
        return Position.from_key(rules.initial_key)
    if rules.initial == "empty":
        return Position(size=rules.size, cells=bytes(rules.size * rules.size))
    pos = Position.start(rules.size)
    if rules.obstacles:
        cells = bytearray(pos.cells)
        for idx in rules.obstacles:
            cells[idx] = 3
        pos = Position(size=rules.size, cells=bytes(cells), to_move=BLACK)
    return pos


# --------------------------------------------------------------------------
# Outcome
# --------------------------------------------------------------------------

def decide(
    pos: Position,
    rules: RuleSet,
    *,
    violation: str | None = None,
    offender: int | None = None,
    reason: str = "normal",
    resign_by: int | None = None,
) -> Outcome:
    """Authoritative result of a finished (or aborted) game.

    ``violation`` + ``offender`` describe a rules breach; the offender loses.
    """
    black, white = pos.counts()
    objective = rules.objective_at(pos.move_no)
    violations = [violation] if violation else []

    if violation and offender:
        winner = opponent(offender)
        return Outcome(
            winner=winner,
            reason=violation,
            black=black,
            white=white,
            objective=objective,
            detail=f"{'black' if offender == BLACK else 'white'} violated: {violation}",
            violations=violations,
        )
    if resign_by:
        return Outcome(
            winner=opponent(resign_by),
            reason="forfeit",
            black=black,
            white=white,
            objective=objective,
            detail=f"{'black' if resign_by == BLACK else 'white'} resigned",
            violations=violations,
        )

    if objective == "standard":
        if black > white:
            return Outcome(BLACK, reason, black, white, objective)
        if white > black:
            return Outcome(WHITE, reason, black, white, objective)
        return Outcome(0, reason, black, white, objective)

    if objective == "exact":
        tb = rules.target_for(BLACK)
        tw = rules.target_for(WHITE)
        if tb is None or tw is None:
            raise ValueError("exact mode requires a target for both players")
        db = abs(black - tb)
        dw = abs(white - tw)
        detail = f"|{black}-{tb}|={db} vs |{white}-{tw}|={dw}"
        if db < dw:
            return Outcome(BLACK, reason, black, white, objective, detail)
        if dw < db:
            return Outcome(WHITE, reason, black, white, objective, detail)
        return Outcome(0, reason, black, white, objective, detail)

    if objective == "hidden":
        # Each side is judged against its own private goal; the engine compares
        # how well each side met its own objective (normalised 0..1).
        gb = rules.hidden_goal_for(BLACK) or "anti"
        gw = rules.hidden_goal_for(WHITE) or "anti"

        def score(count: int, goal: str) -> float:
            if goal == "standard":
                return count / 64.0
            if goal == "anti":
                return 1.0 - count / 64.0
            return 0.5

        sb, sw = score(black, gb), score(white, gw)
        detail = f"black({gb})={sb:.3f} white({gw})={sw:.3f}"
        if abs(sb - sw) < 1e-9:
            return Outcome(0, reason, black, white, objective, detail)
        return Outcome(BLACK if sb > sw else WHITE, reason, black, white, objective, detail)

    # anti — the official rule: fewest own discs wins
    if black < white:
        return Outcome(BLACK, reason, black, white, objective)
    if white < black:
        return Outcome(WHITE, reason, black, white, objective)
    return Outcome(0, reason, black, white, objective)


def objective_payload(rules: RuleSet, player: int, pos: Position) -> dict[str, Any]:
    """The objective information a bot is allowed to see."""
    if rules.mode == "hidden":
        goal = rules.hidden_goal_for(player) or "anti"
        return {"objective": goal, "visibility": "private", "target": None}
    if rules.mode == "exact":
        return {
            "objective": "exact",
            "visibility": "public",
            "target": rules.target_for(player),
        }
    if rules.mode == "switch":
        return {
            "objective": rules.objective_at(pos.move_no),
            "visibility": "public",
            "switches": [[int(a), b] for a, b in rules.switches],
        }
    return {"objective": rules.objective_at(pos.move_no), "visibility": "public", "target": None}
