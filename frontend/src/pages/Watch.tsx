import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Board from '../components/Board'
import { Note, Panel, SectionHead } from '../components/Widgets'
import {
  BLACK,
  WHITE,
  counts,
  decide,
  isTerminal,
  legalMoves,
  play,
  startPosition,
  type Position,
  type RuleSet,
} from '../lib/engine'
import { WEB_BOTS, botById, type WebState } from '../lib/bots'
import { useUi } from '../state'

const RULES: RuleSet = { id: 'anti-8', name: 'Anti-8', mode: 'anti', size: 8 }

export default function Watch() {
  const { t, lang } = useUi()
  const [blackId, setBlackId] = useState('positional')
  const [whiteId, setWhiteId] = useState('minimax')
  const [pos, setPos] = useState<Position>(() => startPosition(8))
  const [lastMove, setLastMove] = useState<number | null>(null)
  const [flipped, setFlipped] = useState<number[]>([])
  const [running, setRunning] = useState(false)
  const [speed, setSpeed] = useState(420)
  const [moves, setMoves] = useState<number[]>([])
  const [timings, setTimings] = useState<{ black: number[]; white: number[] }>({ black: [], white: [] })
  const timer = useRef<number | null>(null)

  const legal = useMemo(() => legalMoves(pos), [pos])
  const terminal = useMemo(() => isTerminal(pos), [pos])
  const outcome = useMemo(() => (terminal ? decide(pos, RULES) : null), [terminal, pos])
  const [b, w] = counts(pos)

  const reset = useCallback(() => {
    if (timer.current) window.clearTimeout(timer.current)
    setPos(startPosition(8))
    setLastMove(null)
    setFlipped([])
    setMoves([])
    setTimings({ black: [], white: [] })
    setRunning(false)
  }, [])

  const step = useCallback(() => {
    setPos((p) => {
      if (isTerminal(p)) return p
      const lg = legalMoves(p)
      if (!lg.length) return p
      const id = p.toMove === BLACK ? blackId : whiteId
      const bot = botById(id)
      if (!bot) return p
      const state: WebState = { pos: p, you: p.toMove, legal: lg, moveNo: p.moveNo, seed: 777, objective: 'anti' }
      const t0 = performance.now()
      let mv = lg[0]
      try {
        mv = bot.choose(state)
      } catch {
        mv = lg[0]
      }
      if (!lg.includes(mv)) mv = lg[0]
      const elapsed = performance.now() - t0
      const r = play(p, mv)
      setLastMove(mv)
      setFlipped(r.flipped)
      setMoves((m) => [...m, mv])
      setTimings((tm) =>
        p.toMove === BLACK
          ? { ...tm, black: [...tm.black, elapsed] }
          : { ...tm, white: [...tm.white, elapsed] },
      )
      return r.pos
    })
  }, [blackId, whiteId])

  useEffect(() => {
    if (!running || terminal) return
    timer.current = window.setTimeout(() => step(), speed)
    return () => {
      if (timer.current) window.clearTimeout(timer.current)
    }
  }, [running, terminal, step, speed, pos])

  const avg = (xs: number[]) => (xs.length ? xs.reduce((a, c) => a + c, 0) / xs.length : 0)
  const blackBot = WEB_BOTS.find((x) => x.id === blackId)
  const whiteBot = WEB_BOTS.find((x) => x.id === whiteId)

  return (
    <>
      <SectionHead eyebrow="BOT VS BOT" title={t('watch.title')} lede={t('watch.lede')} />

      <div className="split">
        <div>
          <div className="board-wrap">
            <Board pos={pos} legal={running || terminal ? [] : legal} onPlay={(i) => {
              if (terminal) return
              const r = play(pos, i)
              setPos(r.pos); setLastMove(i); setFlipped(r.flipped); setMoves((m) => [...m, i])
            }} lastMove={lastMove} flipped={flipped} showHints={false} />
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div className="row" style={{ gap: 16, fontFamily: 'var(--mono)', fontSize: '0.82rem' }}>
                <span>
                  <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: 'var(--black-disc)', marginRight: 6 }} />
                  {b}
                </span>
                <span>
                  <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: 'var(--white-disc)', border: '1px solid var(--white-disc-edge)', marginRight: 6 }} />
                  {w}
                </span>
                <span style={{ color: 'var(--muted)' }}>
                  {t('common.moves')}: {moves.length} · {pos.toMove === BLACK ? t('common.black') : t('common.white')} {t('play.turn')}
                </span>
              </div>
              <div className="row tight">
                <button className="btn small" onClick={() => setRunning((r) => !r)} disabled={terminal}>
                  {running ? t('watch.pause') : t('watch.run')}
                </button>
                <button className="btn small" onClick={step} disabled={terminal || running}>{t('watch.step')}</button>
                <button className="btn small" onClick={reset}>{t('watch.reset')}</button>
              </div>
            </div>
          </div>

          {terminal && outcome && (
            <Panel style={{ marginTop: 18 }}>
              <div className="eyebrow">{t('watch.finished')}</div>
              <div style={{ fontFamily: 'var(--serif)', fontSize: '1.3rem' }}>
                {outcome.winner === 0
                  ? t('play.draw')
                  : `${outcome.winner === BLACK ? blackBot?.name : whiteBot?.name} — ${t('common.winner')}`}
              </div>
              <div className="tag" style={{ marginTop: 6 }}>
                {b}:{w} · {moves.length} {t('common.moves')} · {outcome.objective}
              </div>
              <Note>
                {lang === 'zh'
                  ? '反黑白棋中棋子少的一方获胜，因此上方的“胜者”往往是棋盘上看起来更弱的一方。'
                  : 'In Anti-Othello the side with fewer discs wins, so the "winner" above is often the side that looks weaker on the board.'}
              </Note>
            </Panel>
          )}
        </div>

        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('watch.black')}>
            <BotSelect value={blackId} onChange={(v) => { setBlackId(v); reset() }} exclude={whiteId} />
            <dl className="kv" style={{ marginTop: 12 }}>
              <dt>{t('common.strategy')}</dt>
              <dd>{blackBot?.strategy}</dd>
              <dt>{t('bots.avgMs')}</dt>
              <dd>{avg(timings.black).toFixed(1)} ms</dd>
              <dt>{lang === 'zh' ? '手数' : 'Moves'}</dt>
              <dd>{timings.black.length}</dd>
            </dl>
          </Panel>

          <Panel title={t('watch.white')}>
            <BotSelect value={whiteId} onChange={(v) => { setWhiteId(v); reset() }} exclude={blackId} />
            <dl className="kv" style={{ marginTop: 12 }}>
              <dt>{t('common.strategy')}</dt>
              <dd>{whiteBot?.strategy}</dd>
              <dt>{t('bots.avgMs')}</dt>
              <dd>{avg(timings.white).toFixed(1)} ms</dd>
              <dt>{lang === 'zh' ? '手数' : 'Moves'}</dt>
              <dd>{timings.white.length}</dd>
            </dl>
          </Panel>

          <Panel title={t('watch.speed')}>
            <input
              type="range"
              min={60}
              max={1500}
              step={40}
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value))}
              style={{ width: '100%' }}
            />
            <div className="tag" style={{ marginTop: 8 }}>{speed} ms / {lang === 'zh' ? '手' : 'move'}</div>
            <Note>
              {lang === 'zh'
                ? '浏览器内运行的是与排行榜同源的策略实现；搜索深度与时间控制为网页版适配，棋力可能与服务器版本不同。'
                : 'These are the same strategies as the ladder bots, adapted for the browser. Search depth and time control differ, so strength may differ from the server version.'}
            </Note>
          </Panel>
        </div>
      </div>
    </>
  )
}

function BotSelect({
  value,
  onChange,
  exclude,
}: {
  value: string
  onChange: (v: string) => void
  exclude?: string
}) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} style={{ width: '100%' }}>
      {WEB_BOTS.map((b) => (
        <option key={b.id} value={b.id} disabled={b.id === exclude}>
          {b.name} — {b.strategy}
        </option>
      ))}
    </select>
  )
}
