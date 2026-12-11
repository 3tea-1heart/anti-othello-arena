import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, cached, type BotEntry } from '../lib/api'
import { useAsync } from '../lib/hooks'
import { useUi } from '../state'
import { Empty, ErrorBox, Loading, Panel, Pill, SectionHead } from '../components/Widgets'

export default function Bots() {
  const { t, lang } = useUi()
  const state = useAsync(() => cached('bots', api.bots), [])
  const [family, setFamily] = useState('all')
  const [q, setQ] = useState('')

  const bots: BotEntry[] = state.data?.bots ?? []
  const families = useMemo(() => ['all', ...Array.from(new Set(bots.map((b) => b.family)))], [bots])

  if (state.error) return <ErrorBox error={state.error} />
  if (state.loading || !state.data) return <Loading />

  const shown = bots.filter(
    (b) =>
      (family === 'all' || b.family === family) &&
      (!q ||
        b.name.toLowerCase().includes(q.toLowerCase()) ||
        b.strategy.toLowerCase().includes(q.toLowerCase()) ||
        b.summary.toLowerCase().includes(q.toLowerCase())),
  )

  return (
    <>
      <SectionHead eyebrow="CATALOGUE" title={t('bots.title')} lede={t('bots.lede')} />

      <div className="row" style={{ marginBottom: 18, gap: 12 }}>
        <label className="field">
          {t('common.family')}
          <select value={family} onChange={(e) => setFamily(e.target.value)}>
            {families.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </label>
        <label className="field" style={{ minWidth: 220 }}>
          {t('common.search')}
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="corner, mobility, search…" />
        </label>
      </div>

      {shown.length === 0 ? (
        <Empty>{t('common.empty')}</Empty>
      ) : (
        <div className="grid two">
          {shown.map((b) => (
            <Panel key={b.id}>
              <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <Link to={`/bots/${b.id}`} style={{ fontFamily: 'var(--serif)', fontSize: '1.18rem' }}>
                    {b.name}
                  </Link>
                  <div className="tag" style={{ marginTop: 2 }}>
                    {b.strategy} · {b.language} · v{b.version}
                  </div>
                </div>
                <div className="row tight">
                  {b.official ? <Pill tone="accent">official</Pill> : <Pill>community</Pill>}
                </div>
              </div>
              <p style={{ fontSize: '0.88rem', color: 'var(--ink-soft)', margin: '12px 0' }}>{b.summary}</p>
              <div className="row" style={{ gap: 18, fontFamily: 'var(--mono)', fontSize: '0.78rem' }}>
                <span>{b.stats?.games ?? 0} {t('common.games')}</span>
                <span>{((b.stats?.score_rate ?? 0) * 100).toFixed(1)}% score</span>
                <span>{(b.stats?.avg_move_ms ?? 0).toFixed(0)} ms</span>
                <span className="spacer" />
                <Link className="tag" to={`/bots/${b.id}`}>{t('common.details')} →</Link>
              </div>
            </Panel>
          ))}
        </div>
      )}

      <Panel style={{ marginTop: 18 }} title={lang === 'zh' ? '如何阅读这些条目' : 'How to read these entries'}>
        <p style={{ fontSize: '0.88rem', marginBottom: 0 }}>
          {lang === 'zh'
            ? '策略类别（family）描述的是机制，而不是强弱：baseline、greedy、heuristic、search、solver、evolution。版本号大不代表更强，强弱只能由真实对局决定。'
            : 'The family describes the mechanism, not the strength: baseline, greedy, heuristic, search, solver, evolution. A higher version number does not mean a stronger bot — only real games decide that.'}
        </p>
      </Panel>
    </>
  )
}
