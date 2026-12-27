import { BLACK, counts, emptyCount, legalMoves, play, type Position } from './engine'

export interface Line {
  score: number
  moves: number[]
}

// Scores always belong to the player who faces the puzzle. An automatic
// pass can leave the same side on move, even several times in succession.
export function solveEndgame(root: Position): Line[] {
  if (root.size !== 8 || emptyCount(root) > 6) throw Error('Expected an 8×8 ending with at most six empty squares')

  function options(pos: Position): Line[] {
    const order = pos.toMove === root.toMove ? -1 : 1
    return legalMoves(pos).map(move => {
      const next = play(pos, move).pos
      const best = options(next)[0]
      if (best) return { score: best.score, moves: [move, ...best.moves] }
      // play() already applied any forced pass. No reply means game over.
      const [b, w] = counts(next)
      return { score: root.toMove === BLACK ? w - b : b - w, moves: [move] }
    }).sort((a, b) => order * (a.score - b.score) || a.moves[0] - b.moves[0])
  }

  return options(root)
}
