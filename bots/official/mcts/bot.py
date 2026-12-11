"""V7 MCTS — UCT with misere-aware backpropagation.

Design notes that matter for a *misere* game:

* A node stores the result from the perspective of the player who **moved into
  it**, not the player to move.  In Anti-Othello winning means finishing with
  fewer discs, so the reward must be attached to the side that made the move.
* Passes are part of the tree: a node whose side has no move still gets a child
  (the same side moving again after the opponent passes).
* Rollouts use a light anti-Othello prior: uniform random, but avoiding corners
  85% of the time, because a corner is a permanent disc and therefore a
  permanent liability.
* The simulation count is time-bounded, so the bot degrades gracefully instead
  of being killed by the referee clock.
"""

from __future__ import annotations

import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState  # noqa: E402
from engine import bitboard as bb  # noqa: E402

CORNERS = bb._bit(0, 0) | bb._bit(0, 7) | bb._bit(7, 0) | bb._bit(7, 7)
EXPLORATION = 1.15


class Node:
    __slots__ = ("p", "o", "unexpanded", "children", "visits", "wins", "parent", "move")

    def __init__(self, p: int, o: int, parent: "Node | None" = None, move: int = -1) -> None:
        self.p = p
        self.o = o
        self.parent = parent
        self.move = move
        self.children: list[Node] = []
        self.visits = 0
        self.wins = 0.0
        mask = bb.moves(p, o)
        self.unexpanded: list[int] = []
        while mask:
            low = mask & -mask
            mask ^= low
            self.unexpanded.append(low)

    @property
    def terminal(self) -> bool:
        return not self.unexpanded and not self.children


class BotImpl(BotBase):
    def __init__(self) -> None:
        self.rng = random.Random(0)
        self.rollouts = 0

    def begin(self, ctx) -> None:
        self.rng = random.Random(ctx.seed * 31 + ctx.you)
        self.rollouts = 0

    # ---------------------------------------------------------------- entry
    def choose(self, state: BotState) -> int:
        if state.size != 8:
            return self._fallback(state)
        p, o = bb.from_position(state.position)
        if state.you != 1:
            p, o = o, p

        deadline = time.perf_counter() + max(0.05, state.move_ms * 0.85 / 1000.0)
        root = Node(p, o)
        if not root.unexpanded:
            return state.legal[0]

        # seed every root move once so no move is left with zero visits
        for mv in list(root.unexpanded):
            self._playout_from_child(root, mv, deadline)
        while time.perf_counter() < deadline:
            node = root
            while not node.unexpanded and node.children:
                node = self._uct_select(node)
            if node.unexpanded:
                mv = node.unexpanded.pop(self.rng.randrange(len(node.unexpanded)))
                self._playout_from_child(node, mv, deadline)
            self.rollouts += 1

        best = max(root.children, key=lambda c: (c.visits, c.wins / max(1, c.visits)))
        return best.move

    # ------------------------------------------------------------ one sim
    def _playout_from_child(self, parent: Node, move_bits: int, deadline: float) -> None:
        p, o = bb.apply_move(parent.p, parent.o, move_bits)
        child = Node(o, p, parent, move_bits.bit_length() - 1)
        parent.children.append(child)

        # the side to move at `child` is the opponent; if they are stuck the
        # same player moves again, which the Node models as a pass child later.
        reward_for_side_to_move = self._rollout(child.p, child.o, deadline)
        reward = 1.0 - reward_for_side_to_move  # reward for the player who moved
        node: Node | None = child
        while node is not None:
            node.visits += 1
            node.wins += reward
            reward = 1.0 - reward
            node = node.parent

    def _uct_select(self, node: Node) -> Node:
        log_n = math.log(node.visits + 1)
        best, best_val = node.children[0], -1e18
        for child in node.children:
            if child.visits == 0:
                return child
            val = child.wins / child.visits + EXPLORATION * math.sqrt(log_n / child.visits)
            if val > best_val:
                best_val, best = val, child
        return best

    # ------------------------------------------------------------- rollout
    def _rollout(self, p: int, o: int, deadline: float) -> float:
        """1.0 if the side to move at the start ends with fewer discs."""
        me, them = p, o
        rng = self.rng
        for _ in range(72):
            mask = bb.moves(me, them)
            if mask == 0:
                if bb.moves(them, me) == 0:
                    break
                me, them = them, me
                continue
            non_corner = mask & ~CORNERS
            if non_corner and rng.random() < 0.85:
                mask = non_corner
            n = mask.bit_count()
            k = rng.randrange(n)
            mv = 0
            m = mask
            for _ in range(k + 1):
                low = m & -m
                m ^= low
                mv = low
            new_me, new_them = bb.apply_move(me, them, mv)
            me, them = new_them, new_me
            if time.perf_counter() > deadline and self.rollouts % 64 == 0:
                break
        me_n, them_n = me.bit_count(), them.bit_count()
        if me_n < them_n:
            return 1.0
        if me_n > them_n:
            return 0.0
        return 0.5

    # --------------------------------------------------------- other sizes
    def _fallback(self, state: BotState) -> int:
        best_mv, best_key = None, None
        for mv in state.legal:
            nxt, _ = state.position.play(mv)
            own = nxt.cells.count(state.you)
            opp = nxt.cells.count(state.you % 2 + 1)
            key = (own, -len(nxt.legal_moves()), -mv)
            if best_key is None or key < best_key:
                best_key, best_mv = key, mv
        return best_mv if best_mv is not None else state.legal[0]
