/**
 * 8x8 bitboard arithmetic in TypeScript, mirroring `engine/bitboard.py`.
 *
 * BigInt keeps the code readable and is fast enough for the shallow searches
 * the browser runs; the server-side Python engine remains the authority.
 */

export const FULL = (1n << 64n) - 1n
const NOT_LEFT = 0xfefefefefefefefen
const NOT_RIGHT = 0x7f7f7f7f7f7f7f7fn

export const bit = (row: number, col: number): bigint => 1n << BigInt(row * 8 + col)

const shE = (x: bigint): bigint => ((x & NOT_RIGHT) << 1n) & FULL
const shW = (x: bigint): bigint => (x & NOT_LEFT) >> 1n
const shN = (x: bigint): bigint => (x << 8n) & FULL
const shS = (x: bigint): bigint => x >> 8n
const shNE = (x: bigint): bigint => ((x & NOT_RIGHT) << 9n) & FULL
const shNW = (x: bigint): bigint => ((x & NOT_LEFT) << 7n) & FULL
const shSE = (x: bigint): bigint => (x & NOT_RIGHT) >> 7n
const shSW = (x: bigint): bigint => (x & NOT_LEFT) >> 9n

export const SHIFTS = [shE, shW, shN, shS, shNE, shNW, shSE, shSW]

export const CORNERS = bit(0, 0) | bit(0, 7) | bit(7, 0) | bit(7, 7)

let EDGE = 0n
for (let i = 0; i < 8; i++) {
  EDGE |= bit(0, i) | bit(7, i) | bit(i, 0) | bit(i, 7)
}
export const EDGE_MASK = EDGE
export const EDGE_NON_CORNER = EDGE & ~CORNERS

export const START_BLACK = bit(3, 4) | bit(4, 3)
export const START_WHITE = bit(3, 3) | bit(4, 4)

export function moves(player: bigint, opp: bigint): bigint {
  const empty = ~(player | opp) & FULL
  let out = 0n
  for (const sh of SHIFTS) {
    let t = sh(player) & opp
    t |= sh(t) & opp
    t |= sh(t) & opp
    t |= sh(t) & opp
    t |= sh(t) & opp
    t |= sh(t) & opp
    out |= sh(t) & empty
  }
  return out
}

export function flips(player: bigint, opp: bigint, move: bigint): bigint {
  let out = 0n
  for (const sh of SHIFTS) {
    let t = 0n
    let x = sh(move) & opp
    let guard = 0
    while (x !== 0n && guard++ < 8) {
      t |= x
      x = sh(x) & opp
    }
    if (sh(t) & player) out |= t
  }
  return out
}

export function applyMove(player: bigint, opp: bigint, move: bigint): [bigint, bigint] {
  const f = flips(player, opp, move)
  return [player | move | f, opp & ~f]
}

export function popcount(x: bigint): number {
  let n = 0
  let v = x
  while (v !== 0n) {
    v &= v - 1n
    n++
  }
  return n
}

export function bitsToIndices(x: bigint): number[] {
  const out: number[] = []
  let v = x
  while (v !== 0n) {
    const low = v & -v
    out.push(low.toString(2).length - 1)
    v ^= low
  }
  return out
}

export function adjacent(x: bigint): bigint {
  let out = 0n
  for (const sh of SHIFTS) out |= sh(x)
  return out
}

/** Sufficient-condition stability: never over-counts. */
export function stableApprox(player: bigint, opp: bigint): bigint {
  let stable = player & CORNERS
  if (stable === 0n) return 0n
  const occupied = player | opp
  for (let iter = 0; iter < 8; iter++) {
    let grew = false
    const cand = player & ~stable
    if (cand === 0n) break
    for (let i = 0; i < 64; i++) {
      const b = 1n << BigInt(i)
      if ((cand & b) === 0n) continue
      const row = Math.floor(i / 8)
      const col = i % 8
      let ok = true
      const dirs: Array<[number, number]> = [
        [-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [1, 1], [-1, 1], [1, -1],
      ]
      for (const [dr, dc] of dirs) {
        let blocked = false
        let r = row + dr
        let c = col + dc
        if (r < 0 || r > 7 || c < 0 || c > 7) blocked = true
        else {
          const nb = 1n << BigInt(r * 8 + c)
          if ((stable & nb) !== 0n || (occupied & nb) === 0n) blocked = true
        }
        if (blocked) continue
        while (r >= 0 && r <= 7 && c >= 0 && c <= 7) {
          const nb = 1n << BigInt(r * 8 + c)
          if ((stable & nb) !== 0n) { blocked = true; break }
          if ((occupied & nb) === 0n) break
          r += dr
          c += dc
        }
        if (!blocked) { ok = false; break }
      }
      if (ok) { stable |= b; grew = true }
    }
    if (!grew) break
  }
  return stable
}

export function fromCells(cells: Uint8Array): [bigint, bigint] {
  let p = 0n
  let o = 0n
  for (let i = 0; i < 64; i++) {
    if (cells[i] === 1) p |= 1n << BigInt(i)
    else if (cells[i] === 2) o |= 1n << BigInt(i)
  }
  return [p, o]
}
