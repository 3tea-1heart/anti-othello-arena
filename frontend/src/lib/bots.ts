/**
 * Browser bots.  Each one is a real implementation of the same strategy as its
 * Python counterpart, ported to run in the page — GitHub Pages cannot execute
 * the server-side Python.
 *
 * `src/bots.test.ts` replays fixtures exported from the Python bots and asserts
 * that the deterministic ones pick the same move.  The random bot cannot be
 * bit-identical (Python's Mersenne Twister is not reproduced here) and the
 * time-limited search bot uses a fixed depth instead of a clock; both are
 * labelled "web edition" in the UI.
 */

import {
  BLACK,
  EMPTY,
  WHITE,
  type Position,
  flips,
  legalMoves,
  play,
} from './engine'
import {
  CORNERS,
  EDGE_NON_CORNER,
  FULL,
  adjacent,
  applyMove,
  bitsToIndices,
  flips as bbFlips,
  fromCells,
  moves as bbMoves,
  popcount,
  stableApprox,
} from './bits'
import {
  MINIMAX_WEIGHTS,
  PHASE_WEIGHTS,
  features,
  phaseOf,
  positionalEval,
  score,
  type Weights,
} from './features'

export interface WebState {
  pos: Position
  you: number
  legal: number[]
  moveNo: number
  seed: number
  objective: string
}

export interface WebBot {
  id: string
  name: string
  strategy: string
  version: string
  family: string
  blurb: string
  /** true when the browser implementation is expected to match Python exactly */
  exact: boolean
  choose(state: WebState): number
}

function bb(state: WebState): [bigint, bigint] {
  const [p, o] = fromCells(state.pos.cells)
  return state.you === BLACK ? [p, o] : [o, p]
}

function pickLowest<T>(items: T[], keyFn: (t: T) => number[]): T {
  let best = items[0]
  let bestKey = keyFn(best)
  for (let i = 1; i < items.length; i++) {
    const k = keyFn(items[i])
    for (let j = 0; j < k.length; j++) {
      if (k[j] < bestKey[j]) { best = items[i]; bestKey = k; break }
      if (k[j] > bestKey[j]) break
    }
  }
  return best
}

// ---------------------------------------------------------------------------
// V0 Random — xorshift32, deterministic per (seed, moveNo)
// ---------------------------------------------------------------------------

function xorshift(seed: number): () => number {
  let s = seed | 0 || 0x9e3779b9
  return () => {
    s ^= s << 13
    s ^= s >>> 17
    s ^= s << 5
    return (s >>> 0) / 4294967296
  }
}

export const randomBot: WebBot = {
  id: 'random',
  name: 'V0 Random',
  strategy: 'uniform-random',
  version: 'web-1.0',
  family: 'baseline',
  blurb: 'Uniform random legal move. The floor of the ladder.',
  exact: false,
  choose(state) {
    const rng = xorshift(state.seed * 1000003 + state.moveNo * 7919 + state.you)
    return state.legal[Math.floor(rng() * state.legal.length) % state.legal.length]
  },
}

// ---------------------------------------------------------------------------
// V1 Greedy Loser
// ---------------------------------------------------------------------------

export const greedyLoserBot: WebBot = {
  id: 'greedy-loser',
  name: 'V1 Greedy Loser',
  strategy: 'one-ply-min-own-discs',
  version: 'web-1.0',
  family: 'greedy',
  blurb: 'Takes the move that leaves it with the fewest discs.',
  exact: true,
  choose(state) {
    const [p, o] = bb(state)
    return pickLowest(state.legal, (mv) => {
      const [np, no] = applyMove(p, o, 1n << BigInt(mv))
      return [popcount(np), -popcount(bbMoves(no, np)), -mv]
    })
  },
}

// ---------------------------------------------------------------------------
// V2 Greedy Winner
// ---------------------------------------------------------------------------

export const greedyWinnerBot: WebBot = {
  id: 'greedy-winner',
  name: 'V2 Greedy Winner',
  strategy: 'one-ply-max-own-discs',
  version: 'web-1.0',
  family: 'greedy',
  blurb: 'Classic Othello greed — the wrong objective, kept as a control.',
  exact: true,
  choose(state) {
    const [p, o] = bb(state)
    return pickLowest(state.legal, (mv) => {
      const [np] = applyMove(p, o, 1n << BigInt(mv))
      return [-popcount(np), -mv]
    })
  },
}

// ---------------------------------------------------------------------------
// V3 Corner Poison
// ---------------------------------------------------------------------------

export const cornerPoisonBot: WebBot = {
  id: 'corner-poison',
  name: 'V3 Corner Poison',
  strategy: 'corner-trap',
  version: 'web-1.0',
  family: 'heuristic',
  blurb: 'Feeds the opponent permanent discs; avoids owning corners.',
  exact: true,
  choose(state) {
    const [p, o] = bb(state)
    const empty = ~(p | o) & FULL
    const adj = adjacent(empty)
    return pickLowest(state.legal, (mv) => {
      const [np, no] = applyMove(p, o, 1n << BigInt(mv))
      const ownCorners = popcount(np & CORNERS)
      const oppCorners = popcount(no & CORNERS)
      const oppMoves = bbMoves(no, np)
      const oppCornerChances = popcount(oppMoves & CORNERS)
      const val =
        -900 * ownCorners +
        260 * (oppCornerChances + 0.5 * oppCorners) -
        7 * popcount(stableApprox(np, no)) +
        5 * popcount(stableApprox(no, np)) +
        3 * popcount(np & adj) -
        4 * popcount(np & EDGE_NON_CORNER) +
        2 * popcount(oppMoves) -
        1 * popcount(bbMoves(np, no))
      return [-val, -mv]
    })
  },
}

// ---------------------------------------------------------------------------
// V4 Mobility Controller
// ---------------------------------------------------------------------------

export const mobilityBot: WebBot = {
  id: 'mobility-controller',
  name: 'V4 Mobility Controller',
  strategy: 'obligation-control',
  version: 'web-1.0',
  family: 'heuristic',
  blurb: 'Controls who is forced to move — obligation is the engine of the game.',
  exact: true,
  choose(state) {
    const [p, o] = bb(state)
    return pickLowest(state.legal, (mv) => {
      const [np, no] = applyMove(p, o, 1n << BigInt(mv))
      const empty = ~(np | no) & FULL
      const oppMob = popcount(bbMoves(no, np))
      const ownMob = popcount(bbMoves(np, no))
      const oppPot = popcount(empty & adjacent(no))
      const ownPot = popcount(empty & adjacent(np))
      const val =
        3 * oppMob + 1.2 * oppPot - 2.2 * ownMob - 0.8 * ownPot +
        (oppMob === 0 ? -400 : 0) -
        55 * popcount(np & CORNERS)
      return [-val, -mv]
    })
  },
}

// ---------------------------------------------------------------------------
// V5 Positional — two plies, phase weights
// ---------------------------------------------------------------------------

export const positionalBot: WebBot = {
  id: 'positional',
  name: 'V5 Positional',
  strategy: 'multi-feature-eval',
  version: 'web-1.0',
  family: 'heuristic',
  blurb: 'Fourteen features, three phases, and the opponent’s best reply.',
  exact: true,
  choose(state) {
    const [p, o] = bb(state)
    return pickLowest(state.legal, (mv) => {
      const [np, no] = applyMove(p, o, 1n << BigInt(mv))
      const oppMoves = bitsToIndices(bbMoves(no, np))
      let val: number
      if (oppMoves.length === 0) {
        val = positionalEval(np, no)
      } else {
        val = Infinity
        for (const reply of oppMoves) {
          const [np2, no2] = applyMove(no, np, 1n << BigInt(reply))
          const v = positionalEval(no2, np2)
          if (v < val) val = v
        }
      }
      return [-val, -mv]
    })
  },
}

// ---------------------------------------------------------------------------
// V6 Minimax — fixed depth alpha-beta (web edition)
// ---------------------------------------------------------------------------

const WIN = 1_000_000

function negamax(
  p: bigint,
  o: bigint,
  depth: number,
  alpha: number,
  beta: number,
  anti: boolean,
): number {
  const moveMask = bbMoves(p, o)
  if (moveMask === 0n) {
    if (bbMoves(o, p) === 0n) {
      const pn = popcount(p)
      const on = popcount(o)
      if (pn === on) return 0
      const win = anti ? pn < on : pn > on
      const margin = Math.abs(pn - on)
      return win ? WIN + margin : -WIN - margin
    }
    return -negamax(o, p, depth, -beta, -alpha, anti)
  }
  if (depth <= 0) {
    const s = score(p, o, MINIMAX_WEIGHTS) * 100
    return anti ? s : -s
  }
  const order = bitsToIndices(moveMask).sort((a, b) => {
    const [an, ao] = applyMove(p, o, 1n << BigInt(a))
    const [bn, bo] = applyMove(p, o, 1n << BigInt(b))
    const ka = popcount(bbMoves(ao, an)) * 3 - popcount(an) * 0.5
    const kb = popcount(bbMoves(bo, bn)) * 3 - popcount(bn) * 0.5
    return kb - ka
  })
  let best = -Infinity
  for (const mv of order) {
    const [np, no] = applyMove(p, o, 1n << BigInt(mv))
    const val = -negamax(no, np, depth - 1, -beta, -alpha, anti)
    if (val > best) best = val
    if (val > alpha) alpha = val
    if (alpha >= beta) break
  }
  return best
}

export const minimaxBot: WebBot = {
  id: 'minimax',
  name: 'V6 Minimax',
  strategy: 'alpha-beta-fixed-depth',
  version: 'web-1.0 (depth 4)',
  family: 'search',
  blurb: 'Negamax with alpha-beta at a fixed depth of 4. Web edition: no clock, no transposition table.',
  exact: false,
  choose(state) {
    const [p, o] = bb(state)
    const anti = state.objective !== 'standard'
    let bestMv = state.legal[0]
    let bestVal = -Infinity
    const order = [...state.legal].sort((a, b) => {
      const [an, ao] = applyMove(p, o, 1n << BigInt(a))
      const [bn, bo] = applyMove(p, o, 1n << BigInt(b))
      return popcount(bbMoves(bo, bn)) - popcount(bbMoves(ao, an))
    })
    for (const mv of order) {
      const [np, no] = applyMove(p, o, 1n << BigInt(mv))
      const val = -negamax(no, np, 3, -Infinity, Infinity, anti)
      if (val > bestVal) { bestVal = val; bestMv = mv }
    }
    return bestMv
  },
}

// ---------------------------------------------------------------------------
// VX Evolution — genome weights, depth 3
// ---------------------------------------------------------------------------

export function makeEvolutionBot(weights: Weights, generation: number): WebBot {
  return {
    id: 'evolution',
    name: 'VX Evolution',
    strategy: 'evolved-weights',
    version: `gen-${generation}`,
    family: 'evolution',
    blurb: 'Weights evolved by the Evolution Lab. Loaded live from the published genome.',
    exact: false,
    choose(state) {
      const [p, o] = bb(state)
      let bestMv = state.legal[0]
      let bestVal = -Infinity
      const search = (pp: bigint, oo: bigint, depth: number, alpha: number, beta: number): number => {
        const mask = bbMoves(pp, oo)
        if (mask === 0n) {
          if (bbMoves(oo, pp) === 0n) {
            const pn = popcount(pp)
            const on = popcount(oo)
            if (pn === on) return 0
            return pn < on ? WIN + (on - pn) : -WIN - (pn - on)
          }
          return -search(oo, pp, depth, -beta, -alpha)
        }
        if (depth <= 0) return score(pp, oo, weights) * 100
        let best = -Infinity
        for (const mv of bitsToIndices(mask)) {
          const [np, no] = applyMove(pp, oo, 1n << BigInt(mv))
          const val = -search(no, np, depth - 1, -beta, -alpha)
          if (val > best) best = val
          if (val > alpha) alpha = val
          if (alpha >= beta) break
        }
        return best
      }
      for (const mv of state.legal) {
        const [np, no] = applyMove(p, o, 1n << BigInt(mv))
        const val = -search(no, np, 2, -Infinity, Infinity)
        if (val > bestVal) { bestVal = val; bestMv = mv }
      }
      return bestMv
    },
  }
}

// ---------------------------------------------------------------------------
// Registry
// ---------------------------------------------------------------------------

export const WEB_BOTS: WebBot[] = [
  randomBot,
  greedyLoserBot,
  greedyWinnerBot,
  cornerPoisonBot,
  mobilityBot,
  positionalBot,
  minimaxBot,
]

export function botById(id: string): WebBot | undefined {
  return WEB_BOTS.find((b) => b.id === id)
}

/** Difficulty presets used by the Play page. */
export const DIFFICULTY = [
  { id: 'random', label: 'Random', note: 'a coin flip with rules' },
  { id: 'greedy-winner', label: 'Greedy Winner', note: 'plays the wrong objective' },
  { id: 'greedy-loser', label: 'Greedy Loser', note: 'naive misere greed' },
  { id: 'corner-poison', label: 'Corner Poison', note: 'feeds you permanent discs' },
  { id: 'mobility-controller', label: 'Mobility', note: 'controls who must move' },
  { id: 'positional', label: 'Positional', note: 'fourteen-feature evaluation' },
  { id: 'minimax', label: 'Minimax', note: 'depth-4 search, the strongest web bot' },
]
