import { Link } from 'react-router-dom'
import { api, cached, type LadderBoard, type Meta, type GameIndexEntry } from '../lib/api'
import { useAsync } from '../lib/hooks'
import { useUi } from '../state'
import { ErrorBox, Loading, Note, Panel, Pill, Stat, Stats } from '../components/Widgets'

export default function Home() {
  const { t, lang } = useUi()
  const meta = useAsync(() => cached('meta', api.meta), [])
  const ladder = useAsync(() => cached('ladder', api.ladder), [])
  const games = useAsync(() => cached('games', api.games), [])

  if (meta.error) return <ErrorBox error={meta.error} />
  if (meta.loading || !meta.data) return <Loading />

  const m: Meta = meta.data
  const board: LadderBoard | undefined = ladder.data?.boards['anti-8']
  const champion = board?.rows?.[0]
  const recent: GameIndexEntry[] = (games.data?.games ?? []).slice(0, 8)

  return (
    <>
      <div className="page-head" style={{ maxWidth: '68ch' }}>
        <div className="eyebrow">{t('home.eyebrow')}</div>
        <h1>{t('home.title')}</h1>
        <p className="lede" style={{ marginTop: 14 }}>{t('home.lede')}</p>
        <div className="row" style={{ marginTop: 20 }}>
          <Link className="btn primary" to="/play">{t('home.enter')}</Link>
          <Link className="btn" to="/studies">{t('nav.studies')}</Link>
          <Link className="btn" to="/analytics">{t('home.research')}</Link>
        </div>
      </div>

      <Stats>
        <Stat k={t('common.games')} v={m.games_total.toLocaleString()} n={`${m.replays_published} ${lang === 'zh' ? '局已发布回放' : 'published replays'}`} />
        <Stat k={t('nav.bots')} v={m.bots_total} n={lang === 'zh' ? '官方与社区' : 'official + community'} />
        <Stat k={t('common.rules')} v={m.rulesets.length} n={lang === 'zh' ? '独立排名体系' : 'separate ladders'} />
        <Stat k="Engine" v={`v${m.engine_version}`} n={lang === 'zh' ? '参考引擎 + 位棋盘' : 'reference + bitboard'} />
      </Stats>

      <div className="split" style={{ marginTop: 30 }}>
        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('home.rule.title')}>
            <ol style={{ margin: 0, paddingLeft: 20, fontSize: '0.92rem' }}>
              <li style={{ marginBottom: 7 }}>{t('home.rule.1')}</li>
              <li style={{ marginBottom: 7 }}>{t('home.rule.2')}</li>
              <li style={{ marginBottom: 7 }}>{t('home.rule.3')}</li>
              <li style={{ marginBottom: 7 }}>{t('home.rule.4')}</li>
              <li>{t('home.rule.5')}</li>
            </ol>
            <Note>{t('home.why.body')}</Note>
          </Panel>

          <Panel
            title={t('home.recent')}
            hint={games.data ? `${m.games_total} total` : ''}
          >
            {recent.length === 0 ? (
              <div className="empty">{t('common.empty')}</div>
            ) : (
              <table className="data">
                <thead>
                  <tr>
                    <th className="nosort">{t('common.size')}</th>
                    <th className="nosort">{t('common.black')}</th>
                    <th className="nosort">{t('common.white')}</th>
                    <th className="nosort num">{lang === 'zh' ? '终局' : 'Final'}</th>
                    <th className="nosort num">{t('common.moves')}</th>
                    <th className="nosort" />
                  </tr>
                </thead>
                <tbody>
                  {recent.map((g) => (
                    <tr key={g.id}>
                      <td className="tag">{g.size}×{g.size}</td>
                      <td style={{ fontWeight: g.winner === 1 ? 600 : 400 }}>{g.black}</td>
                      <td style={{ fontWeight: g.winner === 2 ? 600 : 400 }}>{g.white}</td>
                      <td className="num">
                        {g.black_count}:{g.white_count}
                      </td>
                      <td className="num">{g.plies}</td>
                      <td style={{ textAlign: 'right' }}>
                        <Link className="tag" to={`/replay/${g.id}`}>
                          replay →
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        </div>

        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('home.champion')} hint={board ? `${board.games} ${t('common.games')}` : ''}>
            {!champion ? (
              <div className="empty">{t('common.empty')}</div>
            ) : (
              <>
                <div style={{ fontFamily: 'var(--serif)', fontSize: '1.35rem', marginBottom: 4 }}>
                  {champion.bot}
                </div>
                <div className="row tight" style={{ marginBottom: 14 }}>
                  <Pill tone="accent">Elo {champion.elo.toFixed(0)}</Pill>
                  <Pill>{champion.score_rate.toFixed(3)} score</Pill>
                  {champion.provisional && <Pill tone="warn">{t('ladder.provisional')}</Pill>}
                </div>
                <dl className="kv">
                  <dt>{t('common.games')}</dt>
                  <dd>{champion.games}</dd>
                  <dt>{t('common.wins')} / {t('common.draws')} / {t('common.losses')}</dt>
                  <dd>
                    {champion.wins} / {champion.draws} / {champion.losses}
                  </dd>
                  <dt>{t('bots.avgMs')}</dt>
                  <dd>{champion.avg_move_ms.toFixed(1)} ms</dd>
                  <dt>{lang === 'zh' ? '平均终局棋子' : 'Avg final discs'}</dt>
                  <dd>{champion.avg_discs.toFixed(1)}</dd>
                </dl>
                <div className="row" style={{ marginTop: 16 }}>
                  <Link className="btn small" to="/ladder">{t('nav.ladder')}</Link>
                  {champion.id && (
                    <Link className="btn small" to={`/bots/${champion.id}`}>
                      {t('common.details')}
                    </Link>
                  )}
                </div>
              </>
            )}
          </Panel>

          <Panel title={t('analytics.side')}>
            {ladder.data?.boards['anti-8'] ? (
              <SideSummary />
            ) : (
              <div className="empty">{t('common.empty')}</div>
            )}
          </Panel>
        </div>
      </div>
    </>
  )
}

function SideSummary() {
  const analytics = useAsync(() => cached('analytics', api.analytics), [])
  const { lang } = useUi()
  if (!analytics.data) return <div className="empty">{lang === 'zh' ? '计算中…' : 'computing…'}</div>
  const o = analytics.data.side_advantage.overall
  return (
    <dl className="kv">
      <dt>{lang === 'zh' ? '黑方胜率' : 'Black wins'}</dt>
      <dd>{(o.black_rate * 100).toFixed(1)}%</dd>
      <dt>{lang === 'zh' ? '平局率' : 'Draw rate'}</dt>
      <dd>{(o.draw_rate * 100).toFixed(1)}%</dd>
      <dt>{lang === 'zh' ? '样本' : 'Sample'}</dt>
      <dd>{o.games}</dd>
    </dl>
  )
}
