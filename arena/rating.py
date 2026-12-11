"""Ratings: Elo, Glicko-2, and per-bot aggregate statistics.

Everything here is a pure function of the raw game list, so a leaderboard can
always be rebuilt from ``Games`` and never has to be trusted as stored state.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from engine.core import BLACK, WHITE

DEFAULT_RATING = 1500.0
DEFAULT_RD = 350.0
GLICKO_SCALE = 173.7178


# --------------------------------------------------------------------------
# Elo
# --------------------------------------------------------------------------

def k_factor(games_played: int) -> float:
    """Provisional players move fast, established players move slowly."""
    if games_played < 15:
        return 40.0
    if games_played < 40:
        return 28.0
    return 20.0


def expected_score(rating_a: float, rating_b: float) -> float:
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


@dataclass
class EloState:
    rating: float = DEFAULT_RATING
    games: int = 0
    peak: float = DEFAULT_RATING

    def update(self, opponent: float, score: float) -> None:
        k = k_factor(self.games)
        self.rating += k * (score - expected_score(self.rating, opponent))
        self.games += 1
        self.peak = max(self.peak, self.rating)


def compute_elo(games: Iterable[Mapping[str, Any]], *, start: float = DEFAULT_RATING) -> dict[str, EloState]:
    """Chronological Elo over a game list.

    ``score`` is 1 / 0.5 / 0 for black.  A violation is scored as a normal loss
    for the offender — it is never a win, which is exactly the anti-exploit rule.
    """
    states: dict[str, EloState] = {}
    for g in games:
        b, w = g["black_bot"], g["white_bot"]
        states.setdefault(b, EloState(start, 0, start))
        states.setdefault(w, EloState(start, 0, start))
        rb, rw = states[b].rating, states[w].rating
        if g["winner"] == BLACK:
            sb = 1.0
        elif g["winner"] == WHITE:
            sb = 0.0
        else:
            sb = 0.5
        # simultaneous update from pre-game ratings
        states[b].update(rw, sb)
        states[w].update(rb, 1.0 - sb)
    return states


# --------------------------------------------------------------------------
# Glicko-2
# --------------------------------------------------------------------------

@dataclass
class GlickoState:
    rating: float = DEFAULT_RATING
    rd: float = DEFAULT_RD
    vol: float = 0.06
    games: int = 0

    def g(self, phi: float) -> float:
        return 1.0 / math.sqrt(1.0 + 3.0 * phi * phi / (math.pi ** 2))

    def e(self, mu: float, mu_j: float, phi_j: float) -> float:
        return 1.0 / (1.0 + math.exp(-self.g(phi_j) * (mu - mu_j)))


def _glicko2_update(state: GlickoState, opponents: list[tuple[float, float, float]],
                    tau: float = 0.5) -> None:
    """``opponents`` is a list of (rating, rd, score)."""
    if not opponents:
        return
    mu = (state.rating - 1500.0) / GLICKO_SCALE
    phi = state.rd / GLICKO_SCALE
    sigma = state.vol

    gs, es = [], []
    for r, rd, _s in opponents:
        mu_j = (r - 1500.0) / GLICKO_SCALE
        phi_j = rd / GLICKO_SCALE
        gj = 1.0 / math.sqrt(1.0 + 3.0 * phi_j ** 2 / math.pi ** 2)
        gs.append(gj)
        es.append(1.0 / (1.0 + math.exp(-gj * (mu - mu_j))))

    v = 1.0 / sum(g * g * e * (1 - e) for g, e in zip(gs, es))
    delta = v * sum(g * (s - e) for g, (_r, _rd, s), e in zip(gs, opponents, es))

    a = math.log(sigma * sigma)

    def f(x: float) -> float:
        ex = math.exp(x)
        num = ex * (delta * delta - phi * phi - v - ex)
        den = 2.0 * (phi * phi + v + ex) ** 2
        return num / den - (x - a) / (tau * tau)

    A = a
    if delta * delta > phi * phi + v:
        B = math.log(delta * delta - phi * phi - v)
    else:
        k = 1
        while f(a - k * tau) < 0 and k < 100:
            k += 1
        B = a - k * tau
    fa, fb = f(A), f(B)
    for _ in range(60):
        if abs(B - A) <= 1e-6:
            break
        C = A + (A - B) * fa / (fb - fa)
        fc = f(C)
        if fc * fb <= 0:
            A, fa = B, fb
        else:
            fa /= 2.0
        B, fb = C, fc
    sigma_new = math.exp(A / 2.0)

    phi_star = math.sqrt(phi * phi + sigma_new * sigma_new)
    phi_new = 1.0 / math.sqrt(1.0 / (phi_star * phi_star) + 1.0 / v)
    mu_new = mu + phi_new * phi_new * sum(g * (s - e) for g, (_r, _rd, s), e in zip(gs, opponents, es))

    state.rating = mu_new * GLICKO_SCALE + 1500.0
    state.rd = max(30.0, phi_new * GLICKO_SCALE)
    state.vol = sigma_new
    state.games += len(opponents)


def compute_glicko2(games: Iterable[Mapping[str, Any]], *, period: int = 10) -> dict[str, GlickoState]:
    """Glicko-2 in rating periods of ``period`` games per player.

    Games are grouped into periods so that RD shrinks at a realistic rate
    instead of collapsing after every single game.
    """
    states: dict[str, GlickoState] = {}
    batch: list[Mapping[str, Any]] = []

    def flush() -> None:
        if not batch:
            return
        per_player: dict[str, list[tuple[float, float, float]]] = {}
        for g in batch:
            b, w = g["black_bot"], g["white_bot"]
            states.setdefault(b, GlickoState())
            states.setdefault(w, GlickoState())
            rb, rw = states[b].rating, states[w].rating
            rdb, rdw = states[b].rd, states[w].rd
            sb = 1.0 if g["winner"] == BLACK else (0.0 if g["winner"] == WHITE else 0.5)
            per_player.setdefault(b, []).append((rw, rdw, sb))
            per_player.setdefault(w, []).append((rb, rdb, 1.0 - sb))
        for bot, opps in per_player.items():
            _glicko2_update(states[bot], opps)
        batch.clear()

    for g in games:
        batch.append(g)
        if len(batch) >= period * 4:
            flush()
    flush()
    return states


# --------------------------------------------------------------------------
# Aggregate statistics
# --------------------------------------------------------------------------

@dataclass
class BotStats:
    bot: str
    games: int = 0
    wins: int = 0
    losses: int = 0
    draws: int = 0
    black_games: int = 0
    black_wins: int = 0
    white_games: int = 0
    white_wins: int = 0
    disc_total: int = 0
    diff_total: int = 0
    move_ms_total: float = 0.0
    move_ms_count: int = 0
    move_ms_max: float = 0.0
    timeouts: int = 0
    illegal: int = 0
    crashes: int = 0
    recent: list[int] = field(default_factory=list)  # 1/0/-1, newest last
    opponents: dict[str, list[int]] = field(default_factory=dict)

    @property
    def score(self) -> float:
        return self.wins + 0.5 * self.draws

    @property
    def score_rate(self) -> float:
        return self.score / self.games if self.games else 0.0

    @property
    def win_rate(self) -> float:
        return self.wins / self.games if self.games else 0.0

    @property
    def draw_rate(self) -> float:
        return self.draws / self.games if self.games else 0.0

    @property
    def avg_discs(self) -> float:
        return self.disc_total / self.games if self.games else 0.0

    @property
    def avg_diff(self) -> float:
        return self.diff_total / self.games if self.games else 0.0

    @property
    def avg_move_ms(self) -> float:
        return self.move_ms_total / self.move_ms_count if self.move_ms_count else 0.0

    @property
    def timeout_rate(self) -> float:
        return self.timeouts / self.games if self.games else 0.0

    @property
    def illegal_rate(self) -> float:
        return (self.illegal + self.crashes) / self.games if self.games else 0.0

    def vs(self, opponent: str) -> dict[str, int]:
        w, d, l = self.opponents.get(opponent, [0, 0, 0])
        return {"wins": w, "draws": d, "losses": l}

    def to_dict(self) -> dict[str, Any]:
        return {
            "bot": self.bot,
            "games": self.games,
            "wins": self.wins,
            "losses": self.losses,
            "draws": self.draws,
            "score": self.score,
            "score_rate": round(self.score_rate, 4),
            "win_rate": round(self.win_rate, 4),
            "draw_rate": round(self.draw_rate, 4),
            "black_games": self.black_games,
            "black_wins": self.black_wins,
            "white_games": self.white_games,
            "white_wins": self.white_wins,
            "avg_discs": round(self.avg_discs, 2),
            "avg_diff": round(self.avg_diff, 2),
            "avg_move_ms": round(self.avg_move_ms, 2),
            "max_move_ms": round(self.move_ms_max, 2),
            "timeout_rate": round(self.timeout_rate, 4),
            "illegal_rate": round(self.illegal_rate, 4),
            "recent": self.recent[-20:],
        }


def aggregate(games: Iterable[Mapping[str, Any]]) -> dict[str, BotStats]:
    stats: dict[str, BotStats] = {}

    def get(b: str) -> BotStats:
        if b not in stats:
            stats[b] = BotStats(bot=b)
        return stats[b]

    for g in games:
        b, w = g["black_bot"], g["white_bot"]
        sb, sw = get(b), get(w)
        sb.games += 1
        sw.games += 1
        sb.black_games += 1
        sw.white_games += 1
        sb.disc_total += g["black_count"]
        sw.disc_total += g["white_count"]
        sb.diff_total += g["black_count"] - g["white_count"]
        sw.diff_total += g["white_count"] - g["black_count"]

        if g["winner"] == BLACK:
            sb.wins += 1
            sw.losses += 1
            sb.black_wins += 1
            sb.recent.append(1)
            sw.recent.append(-1)
            sb.opponents.setdefault(w, [0, 0, 0])[0] += 1
            sw.opponents.setdefault(b, [0, 0, 0])[2] += 1
        elif g["winner"] == WHITE:
            sw.wins += 1
            sb.losses += 1
            sw.white_wins += 1
            sb.recent.append(-1)
            sw.recent.append(1)
            sw.opponents.setdefault(b, [0, 0, 0])[0] += 1
            sb.opponents.setdefault(w, [0, 0, 0])[2] += 1
        else:
            sb.draws += 1
            sw.draws += 1
            sb.recent.append(0)
            sw.recent.append(0)
            sb.opponents.setdefault(w, [0, 0, 0])[1] += 1
            sw.opponents.setdefault(b, [0, 0, 0])[1] += 1

        times = g.get("times_ms") or []
        movers = g.get("movers") or []
        if movers and len(movers) == len(times):
            for side, t in zip(movers, times):
                st = sb if side == BLACK else sw
                st.move_ms_total += t
                st.move_ms_count += 1
                st.move_ms_max = max(st.move_ms_max, t)
        elif times:
            # no mover information: attribute the mean to both sides, flagged
            # by the fact that counts are halved per side
            mean = sum(times) / len(times)
            for st in (sb, sw):
                st.move_ms_total += mean * len(times) / 2
                st.move_ms_count += len(times) / 2
                st.move_ms_max = max(st.move_ms_max, max(times))
        reason = g.get("reason", "normal")
        offender_black = g["winner"] == WHITE and reason in ("timeout", "illegal", "crash", "protocol", "forfeit")
        offender_white = g["winner"] == BLACK and reason in ("timeout", "illegal", "crash", "protocol", "forfeit")
        if reason == "timeout":
            (sb if offender_black else sw).timeouts += 1
        elif reason == "illegal":
            (sb if offender_black else sw).illegal += 1
        elif reason in ("crash", "protocol"):
            (sb if offender_black else sw).crashes += 1
    return stats


def leaderboard(games: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Elo + Glicko-2 + aggregates, sorted by Elo."""
    elo = compute_elo(games)
    glicko = compute_glicko2(games)
    stats = aggregate(games)
    rows = []
    for bot, st in stats.items():
        e = elo.get(bot, EloState())
        g2 = glicko.get(bot, GlickoState())
        row = st.to_dict()
        row.update({
            "elo": round(e.rating, 1),
            "elo_peak": round(e.peak, 1),
            "glicko2": round(g2.rating, 1),
            "glicko2_rd": round(g2.rd, 1),
            "provisional": st.games < 20,
        })
        rows.append(row)
    rows.sort(key=lambda r: (-r["elo"], -r["games"]))
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return rows


def head_to_head(games: list[Mapping[str, Any]]) -> dict[str, dict[str, dict[str, int]]]:
    """Nested win/loss matrix: ``matrix[a][b] = {wins, draws, losses}`` from a's view."""
    matrix: dict[str, dict[str, dict[str, int]]] = {}
    for g in games:
        b, w = g["black_bot"], g["white_bot"]
        matrix.setdefault(b, {}).setdefault(w, {"wins": 0, "draws": 0, "losses": 0})
        matrix.setdefault(w, {}).setdefault(b, {"wins": 0, "draws": 0, "losses": 0})
        if g["winner"] == BLACK:
            matrix[b][w]["wins"] += 1
            matrix[w][b]["losses"] += 1
        elif g["winner"] == WHITE:
            matrix[w][b]["wins"] += 1
            matrix[b][w]["losses"] += 1
        else:
            matrix[b][w]["draws"] += 1
            matrix[w][b]["draws"] += 1
    return matrix
