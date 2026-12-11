/** Static data access. Everything is a JSON file produced by `arena export`. */

import type { RuleSet } from './engine'

const BASE = import.meta.env.BASE_URL || '/'

export interface Meta {
  generated_at: string
  engine_version: string
  project: string
  counts: Record<string, number>
  rulesets: RuleSet[]
  games_total: number
  replays_published: number
  bots_total: number
  mode: string
  notes: string
  [k: string]: unknown
}

export interface BotStats {
  bot: string
  games: number
  wins: number
  losses: number
  draws: number
  score: number
  score_rate: number
  win_rate: number
  draw_rate: number
  black_games: number
  black_wins: number
  white_games: number
  white_wins: number
  avg_discs: number
  avg_diff: number
  avg_move_ms: number
  max_move_ms: number
  timeout_rate: number
  illegal_rate: number
  recent: number[]
}

export interface BotEntry {
  id: string
  name: string
  author: string
  version: string
  language: string
  strategy: string
  family: string
  official: boolean
  summary: string
  description: string
  strengths: string[]
  weaknesses: string[]
  tags: string[]
  sizes: number[]
  modes: string[]
  source_license: string
  stats: BotStats
}

export interface LadderRow extends BotStats {
  rank: number
  elo: number
  elo_peak: number
  glicko2: number
  glicko2_rd: number
  provisional: boolean
  id?: string
  author?: string
  version?: string
  strategy?: string
  family?: string
  official?: boolean
}

export interface LadderBoard {
  ruleset: RuleSet
  games: number
  rows: LadderRow[]
}

export interface GameIndexEntry {
  id: string
  rules_id: string
  size: number
  black: string
  white: string
  winner: number
  black_count: number
  white_count: number
  plies: number
  reason: string
  created_at: string
}

export interface Replay {
  id: string
  rules_id: string
  size: number
  initial_key: string
  black: string
  white: string
  seed: number
  moves: number[]
  movers: number[]
  times_ms: number[]
  black_count: number
  white_count: number
  winner: number
  reason: string
  created_at: string
  engine_version: string
}

export interface Analytics {
  generated_at: string
  games_analysed: number
  side_advantage: {
    overall: { games: number; black_rate: number; draw_rate: number }
    per_ruleset: Record<string, { games: number; black_wins: number; white_wins: number; draws: number; black_rate: number; white_rate: number; draw_rate: number }>
  }
  h2h: Record<string, Record<string, { wins: number; draws: number; losses: number }>>
  families: { families: string[]; matrix: Record<string, Record<string, { wins: number; losses: number; draws: number }>> }
  heatmap: { size: number; total_moves: number; cells: Array<{ row: number; col: number; count: number; share: number; win_rate: number | null }> }
  curves: { sample: number; winner_discs: (number | null)[]; loser_discs: (number | null)[]; mobility: (number | null)[] }
  nontransitivity: Array<{ cycle: string[]; edges: number[]; strength: number }>
  corner_effect: {
    games_with_corner: number
    first_corner_win_rate: number | null
    first_corner_draw_rate: number | null
    first_corner_loss_rate: number | null
    note: string
  }
  by_size: Record<string, { games: number; avg_plies: number }>
}

export interface EvolutionData {
  champion: {
    name: string
    generation: number
    weights: Record<string, number>
    search: Record<string, number>
    hash: string
    promoted_at?: string
  } | null
  runs: Array<{
    run: string
    generations_completed: number
    best: { generation: number; fitness: number; genome: Record<string, unknown> } | null
    history: Array<{
      generation: number
      best_fitness: number
      mean_fitness: number
      games: number
      violations: number
      elapsed: number
      validation?: { score_rate: number; games: number; per_opponent: Record<string, { wins: number; draws: number; losses: number }> }
    }>
    hall_of_fame_size: number
    elapsed_s: number
    config?: Record<string, unknown>
  }>
  promotions: Array<{
    candidate: { name: string; hash: string }
    incumbent: { name: string; hash: string }
    candidate_validation: { score_rate: number; games: number }
    incumbent_validation: { score_rate: number; games: number }
    candidate_test: { score_rate: number; games: number }
    promoted: boolean
    reason: string
    at: string
  }>
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}data/${path}`, { cache: 'no-cache' })
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`)
  return (await res.json()) as T
}

export const api = {
  meta: () => getJson<Meta>('meta.json'),
  bots: () => getJson<{ generated_at: string; bots: BotEntry[] }>('bots.json'),
  ladder: () => getJson<{ generated_at: string; boards: Record<string, LadderBoard> }>('leaderboard.json'),
  games: () => getJson<{ generated_at: string; games: GameIndexEntry[] }>('games.json'),
  replay: (id: string) => getJson<Replay>(`replays/${id}.json`),
  analytics: () => getJson<Analytics>('analytics.json'),
  evolution: () => getJson<EvolutionData>('evolution.json'),
}

/** Small cache so navigating between pages does not refetch everything. */
const cache = new Map<string, Promise<unknown>>()

export function cached<T>(key: string, loader: () => Promise<T>): Promise<T> {
  if (!cache.has(key)) cache.set(key, loader())
  return cache.get(key) as Promise<T>
}
