import { describe, expect, it } from 'vitest'
import { BLACK, counts, emptyCount, fromKey, isTerminal, legalMoves, replay, startPosition } from './lib/engine'
import { solveEndgame } from './lib/endgame'
import studies from './studies.json'

describe('archived endgames', () => {
  for (const study of studies) {
    it(study.id, () => {
      const root = fromKey(study.key)
      const lines = solveEndgame(root)
      expect(lines.length).toBe(legalMoves(root).length)
      expect(Object.fromEntries(lines.map(line => [line.moves[0], line.score]))).toEqual(study.scores)
      expect(lines[0].score).toBeGreaterThan(lines[1].score)
      expect(lines[0].score).toBeGreaterThanOrEqual(0)
      for (const line of lines) {
        const frames = replay(root, line.moves)
        const end = frames[frames.length - 1]
        const [b, w] = counts(end)
        expect(isTerminal(end)).toBe(true)
        expect(root.toMove === BLACK ? w - b : b - w).toBe(line.score)
      }
    })
  }
  it('keeps forced passes and early endings, rejects full-game searches', () => {
    const frames = studies.flatMap(s => {
      const pos = fromKey(s.key)
      return solveEndgame(pos).map(line => replay(pos, line.moves))
    })
    expect(frames.some(path => path.some((p, i) => i > 0 && i < path.length - 1 && p.toMove === path[i - 1].toMove))).toBe(true)
    expect(frames.some(path => emptyCount(path[path.length - 1]) > 0)).toBe(true)
    expect(() => solveEndgame(startPosition())).toThrow()
  })
})
