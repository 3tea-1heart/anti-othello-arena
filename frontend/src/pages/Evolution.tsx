import { api, cached } from '../lib/api'
import { useAsync } from '../lib/hooks'
import { useUi } from '../state'
import { Empty, ErrorBox, Loading, Note, Panel, Pill, SectionHead, Stat, Stats } from '../components/Widgets'
import { LineChart, Legend } from '../components/Charts'

export default function Evolution() {
  const { t, lang } = useUi()
  const state = useAsync(() => cached('evolution', api.evolution), [])
  if (state.error) return <ErrorBox error={state.error} />
  if (state.loading || !state.data) return <Loading />

  const evo = state.data
  const run = evo.runs[0]
  const champion = evo.champion
  const history = run?.history ?? []

  if (!run && !champion) {
    return (
      <>
        <SectionHead eyebrow="EVOLUTION LAB" title={t('evo.title')} lede={t('evo.lede')} />
        <Empty>{t('evo.notTrained')}</Empty>
      </>
    )
  }

  const bestSeries = history.map((h) => h.best_fitness)
  const meanSeries = history.map((h) => h.mean_fitness)
  const valPoints = history.map((h) => (h.validation ? h.validation.score_rate : null))

  return (
    <>
      <SectionHead eyebrow="EVOLUTION LAB" title={t('evo.title')} lede={t('evo.lede')} />

      <Stats>
        <Stat k={t('evo.generation')} v={run?.generations_completed ?? 0} n={`${run?.history?.reduce((a, h) => a + h.games, 0) ?? 0} ${lang === 'zh' ? '局评估' : 'eval games'}`} />
        <Stat k={lang === 'zh' ? '最佳适应度' : 'Best fitness'} v={(run?.best?.fitness ?? 0).toFixed(4)} n={`gen ${run?.best?.generation ?? 0}`} />
        <Stat k={lang === 'zh' ? '种群' : 'Population'} v={String((run?.config?.population as number) ?? '—')} />
        <Stat k={t('evo.budget')} v={`${Math.round(run?.elapsed_s ?? 0)}s`} n={`${(run?.config?.time_per_move_ms as number) ?? '—'} ms/move`} />
      </Stats>

      <div className="split" style={{ marginTop: 22 }}>
        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('evo.curve')} hint={`${history.length} ${lang === 'zh' ? '代' : 'generations'}`}>
            {history.length === 0 ? (
              <Empty>{t('common.empty')}</Empty>
            ) : (
              <>
                <LineChart
                  height={240}
                  yMin={0}
                  yMax={1}
                  formatY={(v) => v.toFixed(2)}
                  series={[
                    { name: lang === 'zh' ? '最优' : 'best', points: bestSeries, color: 'var(--accent)' },
                    { name: lang === 'zh' ? '均值' : 'mean', points: meanSeries, color: 'var(--muted)', dashed: true },
                    { name: lang === 'zh' ? '留出验证' : 'held-out validation', points: valPoints, color: 'var(--warn)' },
                  ]}
                  xLabel={lang === 'zh' ? '代' : 'generation'}
                />
                <Legend
                  series={[
                    { name: lang === 'zh' ? '最优（训练池）' : 'best (training pool)', points: [], color: 'var(--accent)' },
                    { name: lang === 'zh' ? '均值' : 'mean', points: [], color: 'var(--muted)' },
                    { name: lang === 'zh' ? '留出验证' : 'held-out validation', points: [], color: 'var(--warn)' },
                  ]}
                />
                <Note>
                  {lang === 'zh'
                    ? '训练适应度上升不等于实力上升。真正决定晋升的是黄线：留出对手 + 留出开局的验证得分。'
                    : 'Rising training fitness is not rising strength. The promotion decision uses the amber line: held-out opponents on held-out openings.'}
                </Note>
              </>
            )}
          </Panel>

          <Panel title={t('evo.log')}>
            <div className="log">
              {history.map((h) => (
                <div key={h.generation}>
                  <span className="g">gen {String(h.generation).padStart(3, ' ')}</span>{' '}
                  best={h.best_fitness.toFixed(4)} mean={h.mean_fitness.toFixed(4)}{' '}
                  games={h.games}
                  {h.validation ? ` val=${h.validation.score_rate.toFixed(3)}` : ''}
                </div>
              ))}
            </div>
          </Panel>

          <Panel title={t('evo.promotions')}>
            {evo.promotions.length === 0 ? (
              <Empty>{lang === 'zh' ? '尚无晋升记录' : 'No promotions recorded yet'}</Empty>
            ) : (
              <table className="data">
                <thead>
                  <tr>
                    <th className="nosort">{t('common.date')}</th>
                    <th className="nosort">{lang === 'zh' ? '候选' : 'Candidate'}</th>
                    <th className="nosort num">{lang === 'zh' ? '候选验证' : 'Cand. val'}</th>
                    <th className="nosort num">{lang === 'zh' ? '现任验证' : 'Inc. val'}</th>
                    <th className="nosort">{lang === 'zh' ? '结果' : 'Result'}</th>
                  </tr>
                </thead>
                <tbody>
                  {evo.promotions.slice(-8).reverse().map((p, i) => (
                    <tr key={i}>
                      <td className="tag">{p.at.replace('T', ' ').replace('Z', '')}</td>
                      <td>{p.candidate.name}</td>
                      <td className="num">{p.candidate_validation.score_rate.toFixed(3)}</td>
                      <td className="num">{p.incumbent_validation.score_rate.toFixed(3)}</td>
                      <td>{p.promoted ? <Pill tone="accent">promoted</Pill> : <Pill>kept incumbent</Pill>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        </div>

        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('evo.champion')}>
            {!champion ? (
              <Empty>{t('evo.notTrained')}</Empty>
            ) : (
              <>
                <div style={{ fontFamily: 'var(--serif)', fontSize: '1.3rem' }}>{champion.name}</div>
                <div className="row tight" style={{ marginTop: 6 }}>
                  <Pill tone="accent">gen {champion.generation}</Pill>
                  <Pill>{champion.hash}</Pill>
                </div>
                <dl className="kv" style={{ marginTop: 12 }}>
                  <dt>{lang === 'zh' ? '搜索深度' : 'Search depth'}</dt>
                  <dd>{champion.search.depth}</dd>
                  <dt>{lang === 'zh' ? '残局求解阈值' : 'Endgame horizon'}</dt>
                  <dd>{champion.search.endgame_empties}</dd>
                  <dt>{lang === 'zh' ? '时间占比' : 'Time fraction'}</dt>
                  <dd>{champion.search.time_fraction}</dd>
                </dl>
              </>
            )}
          </Panel>

          <Panel title={t('evo.weights')} hint={lang === 'zh' ? '越高越强' : 'higher = better'}>
            {!champion ? (
              <Empty>{t('common.empty')}</Empty>
            ) : (
              <table className="data">
                <thead>
                  <tr>
                    <th className="nosort">{lang === 'zh' ? '特征' : 'Feature'}</th>
                    <th className="nosort num">{lang === 'zh' ? '权重' : 'Weight'}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(champion.weights)
                    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
                    .map(([k, v]) => (
                      <tr key={k}>
                        <td className="mono" style={{ fontSize: '0.78rem' }}>{k}</td>
                        <td className="num" style={{ color: v < 0 ? 'var(--danger)' : 'var(--accent)' }}>
                          {v.toFixed(3)}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            )}
          </Panel>

          <Panel title={lang === 'zh' ? '训练设置' : 'Training setup'}>
            <dl className="kv">
              <dt>{lang === 'zh' ? '训练对手' : 'Train pool'}</dt>
              <dd style={{ fontSize: '0.78rem' }}>{(run?.config?.run_name as string) ? 'random, greedy-loser, greedy-winner, corner-poison, mobility, positional' : '—'}</dd>
              <dt>{lang === 'zh' ? '验证对手' : 'Validation'}</dt>
              <dd style={{ fontSize: '0.78rem' }}>minimax, hybrid</dd>
              <dt>{lang === 'zh' ? '测试对手' : 'Test pool'}</dt>
              <dd style={{ fontSize: '0.78rem' }}>endgame-solver</dd>
              <dt>{lang === 'zh' ? '名人堂' : 'Hall of fame'}</dt>
              <dd>{run?.hall_of_fame_size ?? 0}</dd>
            </dl>
            <Note>{t('evo.note')}</Note>
          </Panel>
        </div>
      </div>
    </>
  )
}
