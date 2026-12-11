import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Board from '../components/Board'
import { Note, Panel, Pill, SectionHead } from '../components/Widgets'
import {
  BLACK,
  WHITE,
  buildInitial,
  counts,
  decide,
  emptyCount,
  isTerminal,
  legalMoves,
  play,
  startPosition,
  type Position,
  type RuleSet,
} from '../lib/engine'
import { DIFFICULTY, botById, type WebBot, type WebState } from '../lib/bots'
import { useUi } from '../state'

/** Simple one-ply fallback used on boards other than 8x8 (the web bots are 8x8). */
function genericMove(pos: Position, you: number, legal: number[]): number {
  let best = legal[0]
  let bestKey: number[] = [Infinity, Infinity]
  for (const mv of legal) {
    const next = play(pos, mv).pos
    const [b, w] = counts(next)
    const own = you === BLACK ? b : w
    const opp = you === BLACK ? w : b
    const key = [own, -legalMoves({ ...next, toMove: you === BLACK ? WHITE : BLACK }).length, -opp]
    for (let i = 0; i < key.length; i++) {
      if (key[i] < bestKey[i]) { best = mv; bestKey = key; break }
      if (key[i] > bestKey[i]) break
    }
  }
  return best
}

interface HistoryEntry {
  pos: Position
  lastMove: number | null
  flipped: number[]
}

const RULES_8: RuleSet = {
  id: 'anti-8',
  name: 'Anti-Othello 8x8',
  mode: 'anti',
  size: 8,
  time_per_move_ms: 1000,
}

export default function Play() {
  const { t, lang } = useUi()
  const [mode, setMode] = useState<'bot' | 'local'>('bot')
  const [botId, setBotId] = useState('positional')
  const [humanColor, setHumanColor] = useState<number>(BLACK)
  const [size, setSize] = useState(8)
  const [showHints, setShowHints] = useState(true)
  const [speed, setSpeed] = useState(320)

  const [history, setHistory] = useState<HistoryEntry[]>(() => [
    { pos: startPosition(8), lastMove: null, flipped: [] },
  ])
  const [thinking, setThinking] = useState(false)
  const [saved, setSaved] = useState(false)
  const timer = useRef<number | null>(null)

  const current = history[history.length - 1]
  const pos = current.pos
  const legal = useMemo(() => legalMoves(pos), [pos])
  const terminal = useMemo(() => isTerminal(pos), [pos])
  const outcome = useMemo(() => (terminal ? decide(pos, { ...RULES_8, size }) : null), [terminal, pos, size])
  const [blackCount, whiteCount] = counts(pos)

  const bot: WebBot | undefined = mode === 'bot' ? botById(botId) : undefined
  const botColor = humanColor === BLACK ? WHITE : BLACK
  const botToMove = mode === 'bot' && !terminal && pos.toMove === botColor

  const reset = useCallback(() => {
    if (timer.current) window.clearTimeout(timer.current)
    setThinking(false)
    setSaved(false)
    setHistory([{ pos: startPosition(size), lastMove: null, flipped: [] }])
  }, [size])

  useEffect(() => {
    reset()
  }, [size, mode, botId, humanColor, reset])

  const applyMove = useCallback(
    (idx: number) => {
      setHistory((h) => {
        const top = h[h.length - 1]
        if (isTerminal(top.pos)) return h
        if (!legalMoves(top.pos).includes(idx)) return h
        const r = play(top.pos, idx)
        return [...h, { pos: r.pos, lastMove: idx, flipped: r.flipped }]
      })
      setSaved(false)
    },
    [],
  )

  // bot turn
  useEffect(() => {
    if (!botToMove || !bot) return
    setThinking(true)
    const delay = Math.max(60, speed)
    timer.current = window.setTimeout(() => {
      const state: WebState = {
        pos,
        you: botColor,
        legal,
        moveNo: pos.moveNo,
        seed: 20260101,
        objective: 'anti',
      }
      let mv: number
      try {
        mv = size === 8 ? bot.choose(state) : genericMove(pos, botColor, legal)
      } catch {
        mv = legal[0]
      }
      if (!legal.includes(mv)) mv = legal[0]
      applyMove(mv)
      setThinking(false)
    }, delay)
    return () => {
      if (timer.current) window.clearTimeout(timer.current)
    }
  }, [botToMove, bot, botColor, pos, legal, size, speed, applyMove])

  const undo = () => {
    setHistory((h) => {
      if (h.length < 2) return h
      // step back to the human's previous turn
      let next = h.slice(0, -1)
      if (mode === 'bot' && next.length > 1 && next[next.length - 1].pos.toMove !== humanColor) {
        next = next.slice(0, -1)
      }
      return next
    })
  }

  const saveGame = () => {
    const moves = history.slice(1).map((h) => h.lastMove).filter((m): m is number => m !== null)
    const payload = {
      rules: { ...RULES_8, size },
      size,
      initial_key: history[0].pos ? undefined : undefined,
      moves,
      final: { black: blackCount, white: whiteCount, winner: outcome?.winner ?? null },
      created_at: new Date().toISOString(),
      note: 'Local game exported from the browser. Re-verify with the Python engine before citing.',
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `anti-othello-local-${Date.now()}.json`
    a.click()
    URL.revokeObjectURL(url)
    setSaved(true)
  }

  const verdict = outcome
    ? outcome.winner === 0
      ? t('play.draw')
      : mode === 'local'
        ? `${outcome.winner === BLACK ? t('common.black') : t('common.white')} — ${t('common.winner')}`
        : outcome.winner === humanColor
          ? t('play.youWin')
          : t('play.youLose')
    : null

  return (
    <>
      <SectionHead eyebrow="LOCAL MATCH" title={t('play.title')} lede={t('play.lede')} />

      <div className="split">
        <div>
          <div className="board-wrap">
            <Board
              pos={pos}
              legal={legal}
              onPlay={applyMove}
              lastMove={current.lastMove}
              flipped={current.flipped}
              showHints={showHints}
              disabled={terminal || (mode === 'bot' && pos.toMove !== humanColor)}
            />
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div className="row" style={{ gap: 16, fontFamily: 'var(--mono)', fontSize: '0.82rem' }}>
                <span>
                  <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: 'var(--black-disc)', marginRight: 6 }} />
                  {blackCount}
                </span>
                <span>
                  <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: 'var(--white-disc)', border: '1px solid var(--white-disc-edge)', marginRight: 6 }} />
                  {whiteCount}
                </span>
                <span style={{ color: 'var(--muted)' }}>
                  {t('play.turn')}: {pos.toMove === BLACK ? t('common.black') : t('common.white')}
                  {thinking ? ` · ${t('play.thinking')}` : ''}
                </span>
              </div>
              <div className="row tight">
                <button className="btn small" onClick={undo} disabled={history.length < 2}>
                  {t('play.undo')}
                </button>
                <button className="btn small" onClick={reset}>{t('play.restart')}</button>
                <button className="btn small" onClick={saveGame}>{t('play.save')}</button>
              </div>
            </div>
          </div>

          {terminal && outcome && (
            <Panel style={{ marginTop: 18 }}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <div>
                  <div className="eyebrow">{t('play.gameover')}</div>
                  <div style={{ fontFamily: 'var(--serif)', fontSize: '1.4rem' }}>{verdict}</div>
                </div>
                <div className="row" style={{ gap: 22, fontFamily: 'var(--mono)' }}>
                  <div>
                    <div className="tag">{t('play.finalCounts')}</div>
                    <div style={{ fontSize: '1.1rem' }}>{blackCount}:{whiteCount}</div>
                  </div>
                  <div>
                    <div className="tag">{t('play.discDiff')}</div>
                    <div style={{ fontSize: '1.1rem' }}>{whiteCount - blackCount}</div>
                  </div>
                  <div>
                    <div className="tag">{t('common.moves')}</div>
                    <div style={{ fontSize: '1.1rem' }}>{history.length - 1}</div>
                  </div>
                </div>
              </div>
              <Note>
                {lang === 'zh'
                  ? `按反黑白棋规则，棋子更少的一方获胜。终局黑 ${blackCount}、白 ${whiteCount}，因此${outcome.winner === 0 ? '双方战平' : (outcome.winner === BLACK ? '黑方' : '白方') + '获胜'}。`
                  : `Under Anti-Othello the side with fewer discs wins. Final counts ${blackCount} black, ${whiteCount} white, so ${outcome.winner === 0 ? 'the game is drawn' : (outcome.winner === BLACK ? 'black' : 'white') + ' wins'}.`}
              </Note>
              {saved && <div className="tag">{lang === 'zh' ? '棋谱已下载' : 'Game downloaded'}</div>}
            </Panel>
          )}
        </div>

        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('play.new')}>
            <div className="grid" style={{ gap: 12 }}>
              <label className="field">
                {t('play.mode')}
                <div className="seg">
                  <button aria-pressed={mode === 'bot'} onClick={() => setMode('bot')}>{t('play.vsBot')}</button>
                  <button aria-pressed={mode === 'local'} onClick={() => setMode('local')}>{t('play.local')}</button>
                </div>
              </label>

              {mode === 'bot' && (
                <label className="field">
                  {t('play.bot')}
                  <select value={botId} onChange={(e) => setBotId(e.target.value)}>
                    {DIFFICULTY.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.label} — {d.note}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {mode === 'bot' && (
                <label className="field">
                  {t('play.yourColor')}
                  <div className="seg">
                    <button aria-pressed={humanColor === BLACK} onClick={() => setHumanColor(BLACK)}>{t('common.black')}</button>
                    <button aria-pressed={humanColor === WHITE} onClick={() => setHumanColor(WHITE)}>{t('common.white')}</button>
                  </div>
                </label>
              )}

              <label className="field">
                {t('play.boardSize')}
                <div className="seg">
                  {[4, 6, 8].map((s) => (
                    <button key={s} aria-pressed={size === s} onClick={() => setSize(s)}>
                      {s}×{s}
                    </button>
                  ))}
                </div>
              </label>

              <label className="field">
                {t('play.speed')}
                <input
                  type="range"
                  min={60}
                  max={1200}
                  step={40}
                  value={speed}
                  onChange={(e) => setSpeed(Number(e.target.value))}
                />
              </label>

              <label className="row" style={{ gap: 8, fontSize: '0.84rem', color: 'var(--muted)' }}>
                <input type="checkbox" checked={showHints} onChange={(e) => setShowHints(e.target.checked)} />
                {t('play.hints')}
              </label>

              <button className="btn primary" onClick={reset}>{t('play.start')}</button>
            </div>
          </Panel>

          <Panel title={t('play.ruleset')} hint="anti-8">
            <dl className="kv">
              <dt>{t('common.mode')}</dt>
              <dd>{t('common.black')} &lt; {t('common.white')} → {t('common.black')} {t('common.wins')}</dd>
              <dt>{t('play.objective')}</dt>
              <dd>{t('play.antiNote')}</dd>
              <dt>{lang === 'zh' ? '空格' : 'Empty squares'}</dt>
              <dd>{emptyCount(pos)}</dd>
              <dt>{lang === 'zh' ? '手数' : 'Ply'}</dt>
              <dd>{pos.moveNo}</dd>
            </dl>
            <div style={{ marginTop: 12 }}>
              <Pill>{lang === 'zh' ? '本地对局 · 不计入排行榜' : 'local game · not ranked'}</Pill>
            </div>
            {size !== 8 && (
              <Note warn>
                {lang === 'zh'
                  ? '浏览器内置机器人针对 8×8 实现；其他尺寸使用简化的单步启发式，棋力显著弱于排行榜版本。'
                  : 'The browser bots are implemented for 8×8. Other sizes fall back to a simplified one-ply heuristic and are noticeably weaker than the ladder versions.'}
              </Note>
            )}
          </Panel>

          <Panel title={t('play.analysis')}>
            <dl className="kv">
              <dt>{lang === 'zh' ? '已走手数' : 'Moves played'}</dt>
              <dd>{history.length - 1}</dd>
              <dt>{lang === 'zh' ? '合法落子数' : 'Legal moves now'}</dt>
              <dd>{legal.length}</dd>
              <dt>{lang === 'zh' ? '你的目标' : 'Your objective'}</dt>
              <dd>{lang === 'zh' ? '让终局棋子更少' : 'finish with fewer discs'}</dd>
            </dl>
            <div className="log" style={{ marginTop: 12 }}>
              {history
                .slice(1)
                .map((h, i) => {
                  const mv = h.lastMove
                  if (mv === null) return null
                  const mover = h.pos.toMove === BLACK ? 'W' : 'B'
                  return (
                    <span key={i} className="g">
                      {i + 1}.{mover}
                      {String.fromCharCode(97 + (mv % size))}
                      {Math.floor(mv / size) + 1}{' '}
                    </span>
                  )
                })}
            </div>
          </Panel>
        </div>
      </div>
    </>
  )
}
