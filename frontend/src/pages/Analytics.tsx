import { useMemo, useState } from 'react'
import { api, cached } from '../lib/api'
import { useAsync } from '../lib/hooks'
import { useUi } from '../state'
import { Empty, ErrorBox, Loading, Note, Panel, SectionHead, Stat, Stats } from '../components/Widgets'
import { Heatmap, Legend, LineChart, ShareBars } from '../components/Charts'

export default function Analytics() {
  const { t, lang } = useUi()
  const state = useAsync(() => cached('analytics', api.analytics), [])
  const [mode, setMode] = useState<'winrate' | 'frequency'>('winrate')

  if (state.error) return <ErrorBox error={state.error} />
  if (state.loading || !state.data) return <Loading />
  const a = state.data

  const side = a.side_advantage.overall
  const per = Object.entries(a.side_advantage.per_ruleset).filter(([, v]) => v.games >= 10)

  const curveLen = Math.max(a.curves.winner_discs.length, a.curves.loser_discs.length)
  const xs = Array.from({ length: curveLen }, (_, i) => i)

  return (
    <>
      <SectionHead eyebrow="MEASUREMENTS" title={t('analytics.title')} lede={t('analytics.lede')} />

      <Stats>
        <Stat k={lang === 'zh' ? '分析样本' : 'Games analysed'} v={a.games_analysed} />
        <Stat k={lang === 'zh' ? '黑方胜率' : 'Black win rate'} v={`${(side.black_rate * 100).toFixed(1)}%`} />
        <Stat k={lang === 'zh' ? '平局率' : 'Draw rate'} v={`${(side.draw_rate * 100).toFixed(1)}%`} />
        <Stat k={lang === 'zh' ? '曲线样本' : 'Curve sample'} v={a.curves.sample} />
      </Stats>

      <div className="grid two" style={{ marginTop: 22 }}>
        <Panel title={t('analytics.side')} hint={`${side.games} ${t('common.games')}`}>
          <table className="data">
            <thead>
              <tr>
                <th className="nosort">{t('common.rules')}</th>
                <th className="nosort num">{t('common.games')}</th>
                <th className="nosort num">{lang === 'zh' ? '黑胜' : 'Black'}</th>
                <th className="nosort num">{lang === 'zh' ? '平' : 'Draw'}</th>
                <th className="nosort num">{lang === 'zh' ? '白胜' : 'White'}</th>
              </tr>
            </thead>
            <tbody>
              {per.map(([rid, v]) => (
                <tr key={rid}>
                  <td>{rid}</td>
                  <td className="num">{v.games}</td>
                  <td className="num">{(v.black_rate * 100).toFixed(1)}%</td>
                  <td className="num">{(v.draw_rate * 100).toFixed(1)}%</td>
                  <td className="num">{(v.white_rate * 100).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Note warn>{t('analytics.caveat')}</Note>
        </Panel>

        <Panel title={t('analytics.corner')} hint={`${a.corner_effect.games_with_corner} ${t('common.games')}`}>
          <ShareBars
            parts={[
              { label: lang === 'zh' ? '先取角者胜' : 'taker wins', value: a.corner_effect.first_corner_win_rate ?? 0, color: 'var(--accent)' },
              { label: lang === 'zh' ? '平局' : 'draw', value: a.corner_effect.first_corner_draw_rate ?? 0, color: 'var(--line-strong)' },
              { label: lang === 'zh' ? '先取角者负' : 'taker loses', value: a.corner_effect.first_corner_loss_rate ?? 0, color: 'var(--danger)' },
            ]}
          />
          <div style={{ marginTop: 16, fontSize: '0.88rem', color: 'var(--ink-soft)' }}>
            {lang === 'zh'
              ? '在反黑白棋里，角是永久棋子，也是永久负债。先取角的一方绝大多数最终失败——但这既是因果，也是选择偏差：只有已经被迫吃子的局面才会出现角。'
              : 'In Anti-Othello a corner is a permanent disc and therefore a permanent debt. The side that takes a corner first loses most of the time — but this is both a cause and a selection effect: corners appear when a side is already being forced to capture.'}
          </div>
          <div className="tag" style={{ marginTop: 8 }}>{a.corner_effect.note}</div>
        </Panel>
      </div>

      <div className="split" style={{ marginTop: 18 }}>
        <Panel
          title={t('analytics.heatmap')}
          hint={
            <span className="seg">
              <button aria-pressed={mode === 'winrate'} onClick={() => setMode('winrate')}>
                {lang === 'zh' ? '胜率' : 'win rate'}
              </button>
              <button aria-pressed={mode === 'frequency'} onClick={() => setMode('frequency')}>
                {lang === 'zh' ? '频率' : 'frequency'}
              </button>
            </span>
          }
        >
          <Heatmap
            cells={a.heatmap.cells}
            size={a.heatmap.size}
            valueOf={
              mode === 'winrate'
                ? (c) => (c.win_rate === null ? 0 : c.win_rate)
                : undefined
            }
            labelOf={(c) =>
              `${c.row},${c.col} · ${c.count} moves · ${
                c.win_rate === null ? 'n/a' : `${(c.win_rate * 100).toFixed(1)}% win`
              }`
            }
          />
          <div className="tag" style={{ marginTop: 10 }}>
            {a.heatmap.total_moves.toLocaleString()} {lang === 'zh' ? '手' : 'moves'} ·{' '}
            {mode === 'winrate'
              ? lang === 'zh'
                ? '颜色越深，落子者最终获胜的比例越高（少于 5 次不显示）'
                : 'darker = higher win rate for the player who moved there (hidden below 5 samples)'
              : lang === 'zh'
                ? '颜色越深，该格被落子的次数越多'
                : 'darker = more moves played on that square'}
          </div>
        </Panel>

        <div className="grid" style={{ gap: 18 }}>
          <Panel title={t('analytics.nontransitive')}>
            {a.nontransitivity.length === 0 ? (
              <Empty>{lang === 'zh' ? '当前样本中未发现稳定的三边克制环' : 'No stable three-way cycle in the current sample'}</Empty>
            ) : (
              <div className="grid" style={{ gap: 10 }}>
                {a.nontransitivity.map((c, i) => (
                  <div key={i} className="row" style={{ fontFamily: 'var(--mono)', fontSize: '0.8rem', gap: 8 }}>
                    <span>{c.cycle[0]}</span>
                    <span style={{ color: 'var(--muted)' }}>→</span>
                    <span>{c.cycle[1]}</span>
                    <span style={{ color: 'var(--muted)' }}>→</span>
                    <span>{c.cycle[2]}</span>
                    <span style={{ color: 'var(--muted)' }}>→</span>
                    <span>{c.cycle[0]}</span>
                    <span className="spacer" />
                    <span className="tag">{c.strength.toFixed(2)}</span>
                  </div>
                ))}
              </div>
            )}
            <Note>
              {lang === 'zh'
                ? '每条边要求至少 4 局且胜率 ≥ 60%。这是样本内的循环，不是已被证明的克制关系。'
                : 'Each edge needs at least 4 games and a 60% score. These are in-sample cycles, not proven counter-relations.'}
            </Note>
          </Panel>

          <Panel title={t('analytics.bySize')}>
            <table className="data">
              <thead>
                <tr>
                  <th className="nosort">{t('common.size')}</th>
                  <th className="nosort num">{t('common.games')}</th>
                  <th className="nosort num">{lang === 'zh' ? '平均手数' : 'Avg plies'}</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(a.by_size).map(([size, v]) => (
                  <tr key={size}>
                    <td>{size}×{size}</td>
                    <td className="num">{v.games}</td>
                    <td className="num">{v.avg_plies.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
      </div>

      <Panel style={{ marginTop: 18 }} title={t('analytics.curves')} hint={`${a.curves.sample} ${lang === 'zh' ? '局' : 'games'}`}>
        <LineChart
          height={240}
          series={[
            { name: lang === 'zh' ? '最终胜者棋子数' : 'eventual winner discs', points: a.curves.winner_discs, color: 'var(--accent)' },
            { name: lang === 'zh' ? '最终败者棋子数' : 'eventual loser discs', points: a.curves.loser_discs, color: 'var(--danger)' },
          ]}
        />
        <Legend
          series={[
            { name: lang === 'zh' ? '最终胜者棋子数' : 'eventual winner discs', points: [], color: 'var(--accent)' },
            { name: lang === 'zh' ? '最终败者棋子数' : 'eventual loser discs', points: [], color: 'var(--danger)' },
          ]}
        />
        <div style={{ marginTop: 18 }}>
          <LineChart
            height={170}
            series={[{ name: 'mobility', points: a.curves.mobility, color: 'var(--muted)' }]}
            xLabel={lang === 'zh' ? '手数' : 'ply'}
          />
          <div className="tag">{lang === 'zh' ? '当前行棋方的平均合法落子数' : 'average legal moves for the side to move'}</div>
        </div>
        <Note>
          {lang === 'zh'
            ? '胜者曲线在开局阶段通常高于败者——因为反黑白棋里“棋子多”在前期并不代表优势，而往往代表已经被迫吃子。这不是因果结论。'
            : 'The winner curve often sits above the loser curve early on: in Anti-Othello holding more discs early does not mean leading, it usually means having been forced to capture. This is not a causal claim.'}
        </Note>
      </Panel>

      <Panel style={{ marginTop: 18 }} title={t('analytics.families')}>
        <FamilyMatrix />
      </Panel>
    </>
  )
}

function FamilyMatrix() {
  const state = useAsync(() => cached('analytics', api.analytics), [])
  const { lang } = useUi()
  const rows = useMemo(() => {
    if (!state.data) return []
    const { families, matrix } = state.data.families
    return families.map((a) => ({
      a,
      cells: families.map((b) => {
        if (a === b) return null
        const rec = matrix[a]?.[b]
        if (!rec) return null
        const n = rec.wins + rec.losses + rec.draws
        if (n === 0) return null
        return { rate: (rec.wins + 0.5 * rec.draws) / n, n }
      }),
    }))
  }, [state.data])

  if (!state.data) return <Empty>{lang === 'zh' ? '计算中…' : 'computing…'}</Empty>
  const families = state.data.families.families

  return (
    <div style={{ overflowX: 'auto' }}>
      <table className="matrix">
        <thead>
          <tr>
            <th />
            {families.map((f) => <th key={f}>{f}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.a}>
              <th style={{ textAlign: 'right' }}>{r.a}</th>
              {r.cells.map((c, i) => (
                <td
                  key={i}
                  style={{
                    background: c ? `color-mix(in srgb, var(--accent) ${Math.round((c.rate - 0.5) * 140 + 40)}%, transparent)` : 'transparent',
                    minWidth: 58,
                  }}
                  title={c ? `${(c.rate * 100).toFixed(1)}% over ${c.n} games` : ''}
                >
                  {c ? `${(c.rate * 100).toFixed(0)}%` : '·'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="tag" style={{ marginTop: 8 }}>
        {lang === 'zh'
          ? '行 = 视角方；单元格 = 该类别对列类别的得分率。同类别对战不计。'
          : 'row = perspective; cell = score rate of the row family against the column family. Same-family games excluded.'}
      </div>
    </div>
  )
}
