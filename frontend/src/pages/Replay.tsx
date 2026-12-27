import { useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import Board from '../components/Board'
import { LineChart, Legend } from '../components/Charts'
import { Empty, ErrorBox, Loading, Note, Panel, Pill, SectionHead } from '../components/Widgets'
import { api, cached, type GameIndexEntry, type Replay as ReplayData } from '../lib/api'
import { useAsync } from '../lib/hooks'
import {
  BLACK,
  WHITE,
  counts,
  decide,
  fromKey,
  isTerminal,
  legalMoves,
  replay,
  type RuleSet,
} from '../lib/engine'
import { useUi } from '../state'

export default function ReplayPage() {
  const { id } = useParams()
  return id ? <ReplayPlayer id={id} /> : <ReplayIndex />
}

function ReplayIndex() {
  const { t, lang } = useUi()
  const state = useAsync(() => cached('games', api.games), [])
  const [q, setQ] = useState('')

  if (state.error) return <ErrorBox error={state.error} />
  if (state.loading || !state.data) return <Loading />

  const games: GameIndexEntry[] = state.data.games.filter(
    (g) =>
      !q ||
      g.black.toLowerCase().includes(q.toLowerCase()) ||
      g.white.toLowerCase().includes(q.toLowerCase()) ||
      g.id.includes(q),
  )

  return (
    <>
      <SectionHead eyebrow="ARCHIVE" title={t('replay.title')} lede={t('replay.lede')} />
      <div className="row" style={{ marginBottom: 16 }}>
        <label className="field" style={{ minWidth: 260 }}>
          {t('common.search')}
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="bot name or game id" />
        </label>
        <div className="spacer" />
        <span className="tag">{games.length} {t('common.games')}</span>
      </div>

      {games.length === 0 ? (
        <Empty>{t('common.empty')}</Empty>
      ) : (
        <Panel>
          <div style={{ overflowX: 'auto' }}>
            <table className="data">
              <thead>
                <tr>
                  <th className="nosort">{t('common.date')}</th>
                  <th className="nosort">{t('common.size')}</th>
                  <th className="nosort">{t('common.black')}</th>
                  <th className="nosort">{t('common.white')}</th>
                  <th className="nosort num">{lang === 'zh' ? '终局' : 'Final'}</th>
                  <th className="nosort num">{t('common.moves')}</th>
                  <th className="nosort">{t('common.reason')}</th>
                  <th className="nosort" />
                </tr>
              </thead>
              <tbody>
                {games.map((g) => (
                  <tr key={g.id}>
                    <td className="tag">{g.created_at.replace('T', ' ').replace('Z', '')}</td>
                    <td className="tag">{g.size}×{g.size}</td>
                    <td style={{ fontWeight: g.winner === 1 ? 600 : 400 }}>{g.black}</td>
                    <td style={{ fontWeight: g.winner === 2 ? 600 : 400 }}>{g.white}</td>
                    <td className="num">{g.black_count}:{g.white_count}</td>
                    <td className="num">{g.plies}</td>
                    <td>
                      {g.reason === 'normal' ? <span className="tag">normal</span> : <Pill tone="danger">{g.reason}</Pill>}
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <Link className="tag" to={`/replay/${g.id}`}>{t('common.open')} →</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </>
  )
}

function ReplayPlayer({ id }: { id: string }) {
  const { t, lang } = useUi()
  const state = useAsync(() => api.replay(id), [id])
  const [params] = useSearchParams()
  const requested = Number(params.get('ply'))
  const [step, setStep] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(320)
  const [copied, setCopied] = useState(false)

  const data: ReplayData | null = state.data

  const states = useMemo(() => {
    if (!data) return []
    try {
      return replay(fromKey(data.initial_key), data.moves)
    } catch {
      return []
    }
  }, [data])

  useEffect(() => {
    setStep(Number.isInteger(requested) && requested >= 0 && requested < states.length ? requested : 0)
    setPlaying(false)
  }, [id, requested, states.length])

  useEffect(() => {
    if (!playing || !data) return
    if (step >= states.length - 1) {
      setPlaying(false)
      return
    }
    const timer = window.setTimeout(() => setStep((s) => Math.min(s + 1, states.length - 1)), speed)
    return () => window.clearTimeout(timer)
  }, [playing, step, states.length, speed, data])

  if (state.error) return <ErrorBox error={state.error} />
  if (state.loading || !data) return <Loading />
  if (states.length === 0) return <ErrorBox error="replay could not be reconstructed" />

  const pos = states[Math.min(step, states.length - 1)]
  const [b, w] = counts(pos)
  const terminal = isTerminal(pos)
  const rules: RuleSet = { id: data.rules_id, name: data.rules_id, mode: 'anti', size: data.size }
  const outcome = terminal ? decide(pos, rules) : null

  const finalPos = states[states.length - 1]
  const [fb, fw] = counts(finalPos)
  const verified = fb === data.black_count && fw === data.white_count

  const discSeries = states.map((p) => counts(p)[0])
  const whiteSeries = states.map((p) => counts(p)[1])
  const mobSeries = states.map((p) => legalMoves(p).length)

  const lastMove = step > 0 ? data.moves[step - 1] : null
  const flipped = step > 0 ? data.moves[step - 1] : null

  const download = () => {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${data.id}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const share = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      setCopied(false)
    }
  }

  return (
    <>
      <div className="crumbs">
        <Link to="/replay">{t('nav.replay')}</Link> / {data.id}
      </div>

      <div className="page-head" style={{ marginBottom: 18 }}>
        <div className="eyebrow">{data.rules_id} · {data.size}×{data.size} · seed {data.seed}</div>
        <h1 style={{ fontSize: 'clamp(1.4rem,2.6vw,2rem)' }}>
          {data.black} <span style={{ color: 'var(--muted)', fontFamily: 'var(--mono)', fontSize: '0.6em' }}>vs</span> {data.white}
        </h1>
      </div>

      <div className="split">
        <div>
          <div className="board-wrap">
            <Board
              pos={pos}
              legal={[]}
              lastMove={lastMove}
              flipped={[]}
              showHints={false}
              disabled
            />
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div className="row" style={{ gap: 14, fontFamily: 'var(--mono)', fontSize: '0.82rem' }}>
                <span>B {b}</span>
                <span>W {w}</span>
                <span style={{ color: 'var(--muted)' }}>
                  {t('common.moves')} {step}/{data.moves.length}
                </span>
              </div>
              <div className="row tight">
                <button className="btn small" onClick={() => { setStep(0); setPlaying(false) }}>{t('replay.first')}</button>
                <button className="btn small" onClick={() => setStep((s) => Math.max(0, s - 1))}>{t('replay.prev')}</button>
                <button className="btn small" onClick={() => setPlaying((p) => !p)}>
                  {playing ? t('replay.pause') : t('replay.play')}
                </button>
                <button className="btn small" onClick={() => setStep((s) => Math.min(states.length - 1, s + 1))}>{t('replay.next')}</button>
                <button className="btn small" onClick={() => { setStep(states.length - 1); setPlaying(false) }}>{t('replay.last')}</button>
              </div>
            </div>

            <input
              type="range"
              min={0}
              max={states.length - 1}
              value={step}
              onChange={(e) => { setStep(Number(e.target.value)); setPlaying(false) }}
              style={{ width: '100%' }}
              aria-label={t('replay.timeline')}
            />

            <div className="row" style={{ gap: 14 }}>
              <label className="field" style={{ flex: 1 }}>
                {t('play.speed')}
                <input type="range" min={60} max={1200} step={40} value={speed} onChange={(e) => setSpeed(Number(e.target.value))} />
              </label>
              <button className="btn small" onClick={share}>{copied ? t('common.copied') : t('replay.share')}</button>
              <button className="btn small" onClick={download}>{t('common.download')}</button>
            </div>
          </div>

          <Panel style={{ marginTop: 18 }} title={t('replay.verify')}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div>
                {verified ? (
                  <span style={{ color: 'var(--accent)' }}>✓ {t('replay.verified')}</span>
                ) : (
                  <span style={{ color: 'var(--danger)' }}>✗ {t('replay.failed')}</span>
                )}
                <div className="tag" style={{ marginTop: 6 }}>
                  {lang === 'zh' ? '记录' : 'record'} {data.black_count}:{data.white_count} ·{' '}
                  {lang === 'zh' ? '回放' : 'replay'} {fb}:{fw} · engine {data.engine_version}
                </div>
              </div>
              {outcome && (
                <div style={{ textAlign: 'right' }}>
                  <div className="tag">{t('common.winner')}</div>
                  <div style={{ fontFamily: 'var(--serif)', fontSize: '1.2rem' }}>
                    {outcome.winner === 0 ? t('play.draw') : outcome.winner === BLACK ? data.black : data.white}
                  </div>
                </div>
              )}
            </div>
          </Panel>
        </div>

        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('replay.discCurve')} hint={`${data.moves.length} plies`}>
            <LineChart
              height={170}
              series={[
                { name: t('common.black'), points: discSeries, color: 'var(--ink)' },
                { name: t('common.white'), points: whiteSeries, color: 'var(--muted)' },
              ]}
            />
            <Legend series={[{ name: t('common.black'), points: [], color: 'var(--ink)' }, { name: t('common.white'), points: [], color: 'var(--muted)' }]} />
          </Panel>

          <Panel title={t('replay.mobilityCurve')}>
            <LineChart height={150} series={[{ name: 'mobility', points: mobSeries, color: 'var(--accent)' }]} />
            <div className="tag" style={{ marginTop: 6 }}>
              {lang === 'zh' ? '当前行棋方的合法落子数' : 'legal moves for the side to move'}
            </div>
          </Panel>

          <Panel title={t('common.moves')}>
            <div className="log">
              {data.moves.map((mv, i) => {
                const mover = data.movers?.[i] ?? (i % 2 === 0 ? 1 : 2)
                const ms = data.times_ms?.[i]
                return (
                  <span
                    key={i}
                    className="g"
                    style={{
                      cursor: 'pointer',
                      color: i + 1 === step ? 'var(--ink)' : undefined,
                      fontWeight: i + 1 === step ? 600 : 400,
                    }}
                    onClick={() => { setStep(i + 1); setPlaying(false) }}
                  >
                    {i + 1}.{mover === BLACK ? 'B' : 'W'}
                    {String.fromCharCode(97 + (mv % data.size))}
                    {Math.floor(mv / data.size) + 1}
                    {ms !== undefined ? ` (${ms.toFixed(0)}ms)` : ''}{' '}
                  </span>
                )
              })}
            </div>
            {flipped !== null && (
              <Note>
                {lang === 'zh' ? '当前高亮为第' : 'Highlighted: move'} {step} {lang === 'zh' ? '手' : ''}
              </Note>
            )}
          </Panel>
        </div>
      </div>
    </>
  )
}
