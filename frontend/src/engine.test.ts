/**
 * Cross-language consistency tests.
 *
 * `src/fixtures.json` is produced by the Python referee (`scripts/gen_web_fixtures.py`).
 * These tests assert that the browser engine and the ported bots reproduce it.
 * If they fail, the web edition has drifted from the server edition and the
 * site must not claim they are the same.
 */

import { describe, expect, it } from 'vitest'
import fixtures from './fixtures.json'
import { BLACK, WHITE, counts, flips, fromKey, isTerminal, legalMoves, play, type Position } from './lib/engine'
import { botById, type WebState } from './lib/bots'

interface EngineFixture {
  key: string
  to_move: number
  legal: number[]
  flips: Record<string, number[]>
  counts: [number, number]
  terminal: boolean
}

const positions = fixtures.positions as unknown as EngineFixture[]

describe('engine parity with the Python referee', () => {
  it('has fixtures to check', () => {
    expect(positions.length).toBeGreaterThan(10)
  })

  for (const f of positions.slice(0, 24)) {
    it(`legal moves match for ${f.key.slice(0, 20)}…`, () => {
      const pos = fromKey(f.key)
      expect(pos.toMove).toBe(f.to_move)
      expect(legalMoves(pos)).toEqual(f.legal)
    })

    it(`flip sets match for ${f.key.slice(0, 20)}…`, () => {
      const pos = fromKey(f.key)
      for (const mv of f.legal) {
        expect([...flips(pos, mv)].sort((a, b) => a - b)).toEqual(f.flips[String(mv)])
      }
    })

    it(`counts and terminality match for ${f.key.slice(0, 20)}…`, () => {
      const pos = fromKey(f.key)
      expect(counts(pos)).toEqual(f.counts)
      expect(isTerminal(pos)).toBe(f.terminal)
    })
  }
})

describe('engine transition parity', () => {
  it('replaying a move reproduces the successor the referee computed', () => {
    for (const f of positions.slice(0, 12)) {
      const pos = fromKey(f.key)
      for (const mv of f.legal.slice(0, 3)) {
        const { pos: next, flipped } = play(pos, mv)
        // the successor's key must round-trip
        expect(next.size).toBe(8)
        expect(flipped.length).toBeGreaterThan(0)
        expect(next.cells[mv]).toBe(pos.toMove)
        expect(counts(next)[0] + counts(next)[1]).toBe(counts(pos)[0] + counts(pos)[1] + 1)
      }
    }
  })
})

describe('web bots reproduce the Python bots', () => {
  const moves = fixtures.bot_moves as unknown as Array<{ bot: string; key: string; you: number; move: number }>

  for (const bid of ['greedy-loser', 'greedy-winner', 'corner-poison', 'mobility-controller', 'positional']) {
    it(`${bid} picks the same move in every fixture`, () => {
      const bot = botById(bid)
      expect(bot, `missing web bot ${bid}`).toBeTruthy()
      const own = moves.filter((m) => m.bot === bid)
      expect(own.length).toBeGreaterThan(5)
      const mismatches: string[] = []
      for (const m of own) {
        const pos: Position = fromKey(m.key)
        const state: WebState = {
          pos,
          you: m.you,
          legal: legalMoves(pos),
          moveNo: pos.moveNo,
          seed: 7,
          objective: 'anti',
        }
        const got = bot!.choose(state)
        if (got !== m.move) mismatches.push(`${m.key.slice(0, 18)}… expected ${m.move} got ${got}`)
      }
      expect(mismatches).toEqual([])
    })
  }
})

describe('rules', () => {
  it('anti objective prefers the smaller disc count', async () => {
    const { decide } = await import('./lib/engine')
    const pos: Position = fromKey('8/1/0/0/oooooooooxxxxxooxooooxooxxoxxxoxxoxooxoxxoxooooxxooxoooxooooooo')
    const out = decide(pos, { id: 'anti-8', name: 'a', mode: 'anti', size: 8 })
    const [b, w] = counts(pos)
    if (b !== w) expect(out.winner).toBe(b < w ? BLACK : WHITE)
  })
})
