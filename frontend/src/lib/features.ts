/**
 * Feature extraction mirroring `engine/features.py`, plus the phase weight
 * tables used by the browser bots.
 */

import {
  CORNERS,
  EDGE_NON_CORNER,
  FULL,
  adjacent,
  moves,
  popcount,
  stableApprox,
} from './bits'

export const FEATURE_NAMES = [
  'disc_diff',
  'mobility',
  'opp_mobility',
  'potential_own',
  'potential_opp',
  'corners_own',
  'corners_opp',
  'edges_own',
  'edges_opp',
  'frontier_own',
  'frontier_opp',
  'stability_own',
  'stability_opp',
  'parity',
] as const

export type FeatureName = (typeof FEATURE_NAMES)[number]
export type Weights = Partial<Record<FeatureName, number>>

export function features(player: bigint, opp: bigint, withStability = true): number[] {
  const myMoves = moves(player, opp)
  const opMoves = moves(opp, player)
  const empty = ~(player | opp) & FULL
  const adjEmpty = adjacent(empty)
  const potOwn = popcount(empty & adjacent(player))
  const potOpp = popcount(empty & adjacent(opp))
  const stabP = withStability ? popcount(stableApprox(player, opp)) : 0
  const stabO = withStability ? popcount(stableApprox(opp, player)) : 0
  return [
    (popcount(player) - popcount(opp)) / 64,
    popcount(myMoves) / 20,
    popcount(opMoves) / 20,
    potOwn / 20,
    potOpp / 20,
    popcount(player & CORNERS) / 4,
    popcount(opp & CORNERS) / 4,
    popcount(player & EDGE_NON_CORNER) / 24,
    popcount(opp & EDGE_NON_CORNER) / 24,
    popcount(player & adjEmpty) / 32,
    popcount(opp & adjEmpty) / 32,
    stabP / 32,
    stabO / 32,
    popcount(empty) % 2 === 1 ? 1 : -1,
  ]
}

export function score(
  player: bigint,
  opp: bigint,
  weights: Weights,
  withStability = false,
): number {
  const f = features(player, opp, withStability)
  let total = 0
  for (let i = 0; i < FEATURE_NAMES.length; i++) {
    const w = weights[FEATURE_NAMES[i]]
    if (w) total += w * f[i]
  }
  return total
}

export function phaseOf(empties: number): 'opening' | 'midgame' | 'endgame' {
  if (empties >= 44) return 'opening'
  if (empties >= 16) return 'midgame'
  return 'endgame'
}

/** The same phase table as `bots/official/positional/bot.py`. */
export const PHASE_WEIGHTS: Record<string, Weights> = {
  opening: {
    disc_diff: -0.15,
    mobility: 0.3,
    opp_mobility: 0.9,
    potential_own: -0.25,
    potential_opp: 0.45,
    corners_own: -1.6,
    corners_opp: 1.1,
    edges_own: -0.5,
    edges_opp: 0.3,
    frontier_own: 0.55,
    frontier_opp: -0.2,
    stability_own: -1.3,
    stability_opp: 0.8,
    parity: 0.1,
  },
  midgame: {
    disc_diff: -0.55,
    mobility: 0.25,
    opp_mobility: 0.7,
    potential_own: -0.15,
    potential_opp: 0.3,
    corners_own: -1.4,
    corners_opp: 1.0,
    edges_own: -0.45,
    edges_opp: 0.3,
    frontier_own: 0.45,
    frontier_opp: -0.15,
    stability_own: -1.1,
    stability_opp: 0.7,
    parity: 0.2,
  },
  endgame: {
    disc_diff: -2.2,
    mobility: 0.1,
    opp_mobility: 0.2,
    potential_own: -0.05,
    potential_opp: 0.1,
    corners_own: -1.0,
    corners_opp: 0.7,
    edges_own: -0.3,
    edges_opp: 0.2,
    frontier_own: 0.2,
    frontier_opp: -0.1,
    stability_own: -0.9,
    stability_opp: 0.6,
    parity: 0.35,
  },
}

export function positionalEval(player: bigint, opp: bigint): number {
  const empties = 64 - popcount(player | opp)
  const w = PHASE_WEIGHTS[phaseOf(empties)]
  const f = features(player, opp, true)
  let total = 0
  for (let i = 0; i < FEATURE_NAMES.length; i++) {
    const ww = w[FEATURE_NAMES[i]]
    if (ww) total += ww * f[i]
  }
  return total
}

/** Same vector as `bots/official/minimax/bot.py`. */
export const MINIMAX_WEIGHTS: Weights = {
  disc_diff: -0.9,
  mobility: 0.2,
  opp_mobility: 0.55,
  potential_own: -0.1,
  potential_opp: 0.25,
  corners_own: -1.3,
  corners_opp: 0.95,
  edges_own: -0.4,
  edges_opp: 0.28,
  frontier_own: 0.42,
  frontier_opp: -0.16,
  stability_own: -1.0,
  stability_opp: 0.65,
  parity: 0.18,
}
