/**
 * TypeScript mirror of `engine/core.py` + `engine/rules.py`.
 *
 * This is the browser's referee.  It must agree with the Python engine move for
 * move; `src/engine.test.ts` checks that against fixtures exported from Python
 * (`scripts/gen_web_fixtures.py`).
 */

export const EMPTY = 0
export const BLACK = 1
export const WHITE = 2
export const WALL = 3

export type Cell = 0 | 1 | 2 | 3

export interface Position {
  size: number
  cells: Uint8Array
  toMove: number
  passes: number
  moveNo: number
}

const DIRS: ReadonlyArray<readonly [number, number]> = [
  [-1, -1], [-1, 0], [-1, 1],
  [0, -1], [0, 1],
  [1, -1], [1, 0], [1, 1],
]

export function opponent(p: number): number {
  return p === BLACK ? WHITE : BLACK
}

export function initialCells(size: number): Uint8Array {
  const cells = new Uint8Array(size * size)
  const a = size / 2 - 1
  const b = size / 2
  cells[a * size + a] = WHITE
  cells[b * size + b] = WHITE
  cells[a * size + b] = BLACK
  cells[b * size + a] = BLACK
  return cells
}

export function startPosition(size = 8): Position {
  return { size, cells: initialCells(size), toMove: BLACK, passes: 0, moveNo: 0 }
}

export function fromKey(key: string): Position {
  const [sizeS, tmS, psS, mnS, body] = key.split('/')
  const size = Number(sizeS)
  const cells = new Uint8Array(size * size)
  const map: Record<string, number> = { '.': EMPTY, x: BLACK, o: WHITE, '#': WALL }
  for (let i = 0; i < body.length; i++) cells[i] = map[body[i]] ?? EMPTY
  return { size, cells, toMove: Number(tmS), passes: Number(psS), moveNo: Number(mnS) }
}

export function toKey(pos: Position): string {
  const sym = ['.', 'x', 'o', '#']
  let body = ''
  for (let i = 0; i < pos.cells.length; i++) body += sym[pos.cells[i]]
  return `${pos.size}/${pos.toMove}/${pos.passes}/${pos.moveNo}/${body}`
}

export function counts(pos: Position): [number, number] {
  let b = 0
  let w = 0
  for (let i = 0; i < pos.cells.length; i++) {
    if (pos.cells[i] === BLACK) b++
    else if (pos.cells[i] === WHITE) w++
  }
  return [b, w]
}

export function emptyCount(pos: Position): number {
  let n = 0
  for (let i = 0; i < pos.cells.length; i++) if (pos.cells[i] === EMPTY) n++
  return n
}

/** Discs flipped by playing `idx` for the side to move. */
export function flips(pos: Position, idx: number): number[] {
  if (pos.cells[idx] !== EMPTY) return []
  const { size, cells, toMove } = pos
  const opp = opponent(toMove)
  const row = Math.floor(idx / size)
  const col = idx % size
  const out: number[] = []
  for (const [dr, dc] of DIRS) {
    const ray: number[] = []
    let r = row + dr
    let c = col + dc
    for (;;) {
      if (r < 0 || r >= size || c < 0 || c >= size) { ray.length = 0; break }
      const v = cells[r * size + c]
      if (v === opp) ray.push(r * size + c)
      else if (v === toMove) break
      else { ray.length = 0; break }
      r += dr
      c += dc
    }
    for (const x of ray) out.push(x)
  }
  return out
}

export function isLegal(pos: Position, idx: number): boolean {
  return idx >= 0 && idx < pos.size * pos.size && flips(pos, idx).length > 0
}

export function legalMoves(pos: Position): number[] {
  const out: number[] = []
  const n = pos.size * pos.size
  for (let i = 0; i < n; i++) if (pos.cells[i] === EMPTY && flips(pos, i).length > 0) out.push(i)
  return out
}

/** Play a move, applying the automatic pass rule. */
export function play(pos: Position, idx: number): { pos: Position; flipped: number[] } {
  const flipped = flips(pos, idx)
  if (flipped.length === 0) throw new Error(`illegal move ${idx}`)
  const cells = new Uint8Array(pos.cells)
  cells[idx] = pos.toMove
  for (const f of flipped) cells[f] = pos.toMove
  const nxt = opponent(pos.toMove)
  const candidate: Position = {
    size: pos.size,
    cells,
    toMove: nxt,
    passes: 0,
    moveNo: pos.moveNo + 1,
  }
  if (legalMoves(candidate).length === 0) {
    return {
      pos: { ...candidate, toMove: pos.toMove, passes: pos.passes + 1 },
      flipped,
    }
  }
  return { pos: candidate, flipped }
}

export function isTerminal(pos: Position): boolean {
  if (emptyCount(pos) === 0) return true
  if (legalMoves(pos).length > 0) return false
  const other: Position = { ...pos, toMove: opponent(pos.toMove) }
  return legalMoves(other).length === 0
}

// ---------------------------------------------------------------------------
// Rulesets and outcome
// ---------------------------------------------------------------------------

export interface RuleSet {
  id: string
  name: string
  mode: 'anti' | 'standard' | 'exact' | 'switch' | 'hidden' | 'custom'
  size: number
  initial?: string
  initial_key?: string | null
  obstacles?: number[]
  switches?: [number, string][]
  targets?: [number, number][]
  hidden_goals?: [number, string][]
  time_per_move_ms?: number
  time_total_ms?: number
  version?: string
  notes?: string
  ranked?: boolean
}

export interface Outcome {
  winner: number
  reason: string
  black: number
  white: number
  objective: string
  detail: string
  violations: string[]
}

export function objectiveAt(rules: RuleSet, ply: number): string {
  if (rules.mode === 'switch') {
    let current = 'standard'
    for (const [at, obj] of rules.switches ?? []) if (ply >= at) current = obj
    return current
  }
  if (rules.mode === 'standard') return 'standard'
  if (rules.mode === 'exact') return 'exact'
  if (rules.mode === 'hidden') return 'hidden'
  return 'anti'
}

export function targetFor(rules: RuleSet, player: number): number | null {
  for (const [p, t] of rules.targets ?? []) if (p === player) return t
  return null
}

export function hiddenGoalFor(rules: RuleSet, player: number): string | null {
  for (const [p, g] of rules.hidden_goals ?? []) if (p === player) return g
  return null
}

export function decide(
  pos: Position,
  rules: RuleSet,
  violation?: { kind: string; offender: number } | null,
): Outcome {
  const [black, white] = counts(pos)
  const objective = objectiveAt(rules, pos.moveNo)
  const violations = violation ? [violation.kind] : []

  if (violation) {
    return {
      winner: opponent(violation.offender),
      reason: violation.kind,
      black,
      white,
      objective,
      detail: `${violation.offender === BLACK ? 'black' : 'white'} violated: ${violation.kind}`,
      violations,
    }
  }

  if (objective === 'standard') {
    const winner = black > white ? BLACK : white > black ? WHITE : 0
    return { winner, reason: 'normal', black, white, objective, detail: '', violations }
  }
  if (objective === 'exact') {
    const tb = targetFor(rules, BLACK) ?? 0
    const tw = targetFor(rules, WHITE) ?? 0
    const db = Math.abs(black - tb)
    const dw = Math.abs(white - tw)
    const winner = db < dw ? BLACK : dw < db ? WHITE : 0
    return {
      winner, reason: 'normal', black, white, objective,
      detail: `|${black}-${tb}|=${db} vs |${white}-${tw}|=${dw}`, violations,
    }
  }
  if (objective === 'hidden') {
    const score = (n: number, goal: string) =>
      goal === 'standard' ? n / 64 : goal === 'anti' ? 1 - n / 64 : 0.5
    const sb = score(black, hiddenGoalFor(rules, BLACK) ?? 'anti')
    const sw = score(white, hiddenGoalFor(rules, WHITE) ?? 'anti')
    const winner = Math.abs(sb - sw) < 1e-9 ? 0 : sb > sw ? BLACK : WHITE
    return {
      winner, reason: 'normal', black, white, objective,
      detail: `black=${sb.toFixed(3)} white=${sw.toFixed(3)}`, violations,
    }
  }
  const winner = black < white ? BLACK : white < black ? WHITE : 0
  return { winner, reason: 'normal', black, white, objective, detail: '', violations }
}

export function buildInitial(rules: RuleSet): Position {
  if (rules.initial_key) return fromKey(rules.initial_key)
  const pos = startPosition(rules.size)
  if (rules.obstacles && rules.obstacles.length) {
    const cells = new Uint8Array(pos.cells)
    for (const idx of rules.obstacles) cells[idx] = WALL
    return { ...pos, cells }
  }
  return pos
}

/** Replay a stored move list, returning every intermediate position. */
export function replay(initial: Position, moves: number[]): Position[] {
  const states = [initial]
  let pos = initial
  for (const mv of moves) {
    const r = play(pos, mv)
    pos = r.pos
    states.push(pos)
  }
  return states
}

export function squareName(idx: number, size: number): string {
  const r = Math.floor(idx / size)
  const c = idx % size
  return `${'abcdefghijklmnop'[c]}${r + 1}`
}
