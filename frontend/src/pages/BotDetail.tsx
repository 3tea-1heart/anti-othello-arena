import { useMemo } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, cached, type Analytics, type BotEntry, type GameIndexEntry, type LadderBoard } from '../lib/api'
import { useAsync } from '../lib/hooks'
import { useUi } from '../state'
import { Empty, ErrorBox, Loading, Note, Panel, Pill, Stat, Stats } from '../components/Widgets'
import { Sparkbars } from '../components/Charts'

export default function BotDetail() {
  const { id = '' } = useParams()
  const { t, lang } = useUi()
  const bots = useAsync(() => cached('bots', api.bots), [])
  const ladder = useAsync(() => cached('ladder', api.ladder), [])
  const games = useAsync(() => cached('games', api.games), [])
  const analytics = useAsync(() => cached('analytics', api.analytics), [])

  const bot: BotEntry | undefined = bots.data?.bots.find((b) => b.id === id)
  const boards: Record<string, LadderBoard> = ladder.data?.boards ?? {}
  const ranks = Object.values(boards)
    .map((bd) => {
      const row = bd.rows.find((r) => r.bot === (bot?.name ?? ''))
      return row ? { ruleset: bd.ruleset.name, size: bd.ruleset.size, ...row } : null
    })
    .filter((x): x is NonNullable<typeof x> => x !== null)

  const h2h = analytics.data?.h2h?.[bot?.name ?? ''] ?? {}
  const h2hRows = useMemo(
    () =>
      Object.entries(h2h)
        .map(([opp, rec]) => ({
          opp,
          ...rec,
          n: rec.wins + rec.draws + rec.losses,
          rate: (rec.wins + 0.5 * rec.draws) / Math.max(1, rec.wins + rec.draws + rec.losses),
        }))
        .sort((a, b) => b.n - a.n),
    [h2h],
  )

  const own = (games.data?.games ?? []).filter(
    (g) => g.black === (bot?.name ?? '') || g.white === (bot?.name ?? ''),
  )
  const representative = useMemo(() => {
    const decisive = own.filter((g) => g.reason === 'normal')
    return [...decisive].sort((a, b) => b.plies - a.plies).slice(0, 5)
  }, [own])

  if (bots.error) return <ErrorBox error={bots.error} />
  if (bots.loading || !bots.data) return <Loading />
  if (!bot) return <Empty>{lang === 'zh' ? '找不到这个机器人' : 'No such bot'}</Empty>

  const s = bot.stats

  return (
    <>
      <div className="crumbs">
        <Link to="/bots">{t('nav.bots')}</Link> / {bot.name}
      </div>

      <div className="page-head">
        <div className="eyebrow">{bot.family.toUpperCase()} · {bot.language.toUpperCase()}</div>
        <div className="row" style={{ alignItems: 'flex-end', gap: 14 }}>
          <h1 style={{ flex: 1, minWidth: 240 }}>{bot.name}</h1>
          {bot.official ? <Pill tone="accent">official</Pill> : <Pill>community</Pill>}
          <Pill>v{bot.version}</Pill>
        </div>
        <p className="lede" style={{ marginTop: 12 }}>{bot.summary}</p>
      </div>

      <Stats>
        <Stat k={t('common.games')} v={s?.games ?? 0} />
        <Stat k={t('common.score')} v={`${((s?.score_rate ?? 0) * 100).toFixed(1)}%`} />
        <Stat k={t('common.wins') + ' / ' + t('common.draws') + ' / ' + t('common.losses')} v={`${s?.wins ?? 0}/${s?.draws ?? 0}/${s?.losses ?? 0}`} />
        <Stat k={t('bots.avgMs')} v={`${(s?.avg_move_ms ?? 0).toFixed(1)} ms`} n={`max ${(s?.max_move_ms ?? 0).toFixed(0)} ms`} />
        <Stat k={lang === 'zh' ? '平均终局棋子' : 'Avg final discs'} v={(s?.avg_discs ?? 0).toFixed(1)} n={`diff ${(s?.avg_diff ?? 0).toFixed(1)}`} />
      </Stats>

      <div className="split" style={{ marginTop: 22 }}>
        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('common.strategy')}>
            <p style={{ fontSize: '0.92rem' }}>{bot.description}</p>
            <div className="grid two" style={{ marginTop: 6 }}>
              <div>
                <div className="eyebrow">{t('bots.strengths')}</div>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: '0.88rem' }}>
                  {bot.strengths.map((x) => <li key={x}>{x}</li>)}
                </ul>
              </div>
              <div>
                <div className="eyebrow">{t('bots.weaknesses')}</div>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: '0.88rem' }}>
                  {bot.weaknesses.map((x) => <li key={x}>{x}</li>)}
                </ul>
              </div>
            </div>
          </Panel>

          <Panel title={t('bots.headToHead')} hint={`${h2hRows.length} ${lang === 'zh' ? '个对手' : 'opponents'}`}>
            {h2hRows.length === 0 ? (
              <Empty>{t('common.empty')}</Empty>
            ) : (
              <table className="data">
                <thead>
                  <tr>
                    <th className="nosort">{lang === 'zh' ? '对手' : 'Opponent'}</th>
                    <th className="nosort num">{t('common.wins')}</th>
                    <th className="nosort num">{t('common.draws')}</th>
                    <th className="nosort num">{t('common.losses')}</th>
                    <th className="nosort num">{t('common.score')}</th>
                    <th className="nosort" style={{ width: 70 }} />
                  </tr>
                </thead>
                <tbody>
                  {h2hRows.map((r) => (
                    <tr key={r.opp}>
                      <td>{r.opp}</td>
                      <td className="num">{r.wins}</td>
                      <td className="num">{r.draws}</td>
                      <td className="num">{r.losses}</td>
                      <td className="num">{r.rate.toFixed(3)}</td>
                      <td>
                        <div style={{ height: 8, background: 'var(--surface-2)', borderRadius: 2, overflow: 'hidden' }}>
                          <div
                            style={{
                              width: `${r.rate * 100}%`,
                              height: '100%',
                              background: r.rate >= 0.5 ? 'var(--accent)' : 'var(--danger)',
                              opacity: 0.7,
                            }}
                          />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>

          <Panel title={t('bots.representative')}>
            {representative.length === 0 ? (
              <Empty>{t('common.empty')}</Empty>
            ) : (
              <table className="data">
                <thead>
                  <tr>
                    <th className="nosort">{t('common.black')}</th>
                    <th className="nosort">{t('common.white')}</th>
                    <th className="nosort num">{lang === 'zh' ? '终局' : 'Final'}</th>
                    <th className="nosort num">{t('common.moves')}</th>
                    <th className="nosort" />
                  </tr>
                </thead>
                <tbody>
                  {representative.map((g: GameIndexEntry) => (
                    <tr key={g.id}>
                      <td>{g.black}</td>
                      <td>{g.white}</td>
                      <td className="num">{g.black_count}:{g.white_count}</td>
                      <td className="num">{g.plies}</td>
                      <td style={{ textAlign: 'right' }}>
                        <Link className="tag" to={`/replay/${g.id}`}>replay →</Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        </div>

        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('common.details')}>
            <dl className="kv">
              <dt>{t('common.author')}</dt>
              <dd>{bot.author}</dd>
              <dt>{t('common.version')}</dt>
              <dd>{bot.version}</dd>
              <dt>{t('common.family')}</dt>
              <dd>{bot.family}</dd>
              <dt>{t('common.source')}</dt>
              <dd>{bot.source_license}</dd>
              <dt>{t('play.boardSize')}</dt>
              <dd>{bot.sizes.join(', ')}</dd>
              <dt>{t('common.mode')}</dt>
              <dd>{bot.modes.join(', ')}</dd>
            </dl>
            <div className="row tight" style={{ marginTop: 12 }}>
              {bot.tags.map((tag) => <Pill key={tag}>{tag}</Pill>)}
            </div>
          </Panel>

          <Panel title={t('bots.bySize')}>
            {ranks.length === 0 ? (
              <Empty>{t('common.empty')}</Empty>
            ) : (
              <table className="data">
                <thead>
                  <tr>
                    <th className="nosort">{t('common.size')}</th>
                    <th className="nosort num">#</th>
                    <th className="nosort num">Elo</th>
                  </tr>
                </thead>
                <tbody>
                  {ranks.map((r) => (
                    <tr key={r.ruleset}>
                      <td>{r.size}×{r.size}</td>
                      <td className="num">{r.rank}</td>
                      <td className="num">{r.elo.toFixed(0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>

          <Panel title={lang === 'zh' ? '最近状态' : 'Recent form'}>
            {s?.recent?.length ? (
              <>
                <Sparkbars values={s.recent} />
                <div className="tag" style={{ marginTop: 8 }}>
                  {lang === 'zh' ? '最近 20 局，左旧右新' : 'last 20 games, oldest left'}
                </div>
              </>
            ) : (
              <Empty>{t('common.empty')}</Empty>
            )}
            <Note>
              {lang === 'zh'
                ? '“样本不足”标记的机器人，其名次不应被当作实力排序。'
                : 'Bots flagged provisional should not have their rank read as a strength ordering.'}
            </Note>
          </Panel>
        </div>
      </div>
    </>
  )
}
