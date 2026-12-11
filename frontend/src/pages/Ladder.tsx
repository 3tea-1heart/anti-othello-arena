import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, cached, type LadderBoard } from '../lib/api'
import { useAsync } from '../lib/hooks'
import { useUi } from '../state'
import { Empty, ErrorBox, Loading, Note, Panel, Pill, SectionHead } from '../components/Widgets'

type SortKey = 'rank' | 'elo' | 'games' | 'score_rate' | 'win_rate' | 'draw_rate' | 'avg_discs' | 'avg_move_ms'

const COLS: Array<{ key: SortKey; zh: string; en: string; num?: boolean }> = [
  { key: 'rank', zh: '#', en: '#' },
  { key: 'elo', zh: 'Elo', en: 'Elo', num: true },
  { key: 'games', zh: '对局', en: 'G', num: true },
  { key: 'score_rate', zh: '得分率', en: 'Score', num: true },
  { key: 'win_rate', zh: '胜率', en: 'Win', num: true },
  { key: 'draw_rate', zh: '平局率', en: 'Draw', num: true },
  { key: 'avg_discs', zh: '平均终局棋子', en: 'Avg discs', num: true },
  { key: 'avg_move_ms', zh: '平均耗时', en: 'ms/move', num: true },
]

export default function Ladder() {
  const { t, lang } = useUi()
  const state = useAsync(() => cached('ladder', api.ladder), [])
  const [rulesId, setRulesId] = useState('anti-8')
  const [sort, setSort] = useState<SortKey>('elo')
  const [asc, setAsc] = useState(false)
  const [q, setQ] = useState('')

  const boards = state.data?.boards ?? {}
  const board: LadderBoard | undefined = boards[rulesId]
  const rows = useMemo(() => {
    if (!board) return []
    const filtered = board.rows.filter(
      (r) =>
        !q ||
        r.bot.toLowerCase().includes(q.toLowerCase()) ||
        (r.author ?? '').toLowerCase().includes(q.toLowerCase()) ||
        (r.strategy ?? '').toLowerCase().includes(q.toLowerCase()),
    )
    const key = sort
    const sorted = [...filtered].sort((a, b) => {
      const av = (a as unknown as Record<string, number>)[key]
      const bv = (b as unknown as Record<string, number>)[key]
      return asc ? av - bv : bv - av
    })
    return sorted
  }, [board, sort, asc, q])

  if (state.error) return <ErrorBox error={state.error} />
  if (state.loading || !state.data) return <Loading />

  const toggle = (k: SortKey) => {
    if (k === sort) setAsc((a) => !a)
    else {
      setSort(k)
      setAsc(k === 'rank' || k === 'avg_discs' || k === 'avg_move_ms')
    }
  }

  return (
    <>
      <SectionHead eyebrow="RATINGS" title={t('ladder.title')} lede={t('ladder.lede')} />

      <div className="row" style={{ marginBottom: 18, gap: 12 }}>
        <label className="field" style={{ minWidth: 220 }}>
          {t('ladder.ruleset')}
          <select value={rulesId} onChange={(e) => setRulesId(e.target.value)}>
            {Object.values(boards).map((bd) => (
              <option key={bd.ruleset.id} value={bd.ruleset.id}>
                {bd.ruleset.name} ({bd.games} {t('common.games')})
              </option>
            ))}
          </select>
        </label>
        <label className="field" style={{ minWidth: 200 }}>
          {t('common.search')}
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="minimax, greedy, official…" />
        </label>
        <div className="spacer" />
        <div className="tag" style={{ alignSelf: 'flex-end' }}>
          {board ? `${board.games} ${t('common.games')} · ${board.rows.length} ${t('nav.bots')}` : ''}
        </div>
      </div>

      <Panel hint={board ? `rules v${board.ruleset.version}` : undefined} title={board?.ruleset.name}>
        {!board || rows.length === 0 ? (
          <Empty>{t('common.empty')}</Empty>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="data">
              <thead>
                <tr>
                  {COLS.map((c) => (
                    <th
                      key={c.key}
                      className={c.num ? 'num' : ''}
                      onClick={() => toggle(c.key)}
                      title="sort"
                    >
                      {lang === 'zh' ? c.zh : c.en}
                      {sort === c.key ? (asc ? ' ↑' : ' ↓') : ''}
                    </th>
                  ))}
                  <th className="nosort">{t('common.strategy')}</th>
                  <th className="nosort">{t('common.author')}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.bot}>
                    <td className="rank">{r.rank}</td>
                    <td className="num" style={{ fontWeight: 600 }}>{r.elo.toFixed(1)}</td>
                    <td className="num">{r.games}</td>
                    <td className="num">{r.score_rate.toFixed(3)}</td>
                    <td className="num">{r.win_rate.toFixed(3)}</td>
                    <td className="num">{r.draw_rate.toFixed(3)}</td>
                    <td className="num">{r.avg_discs.toFixed(1)}</td>
                    <td className="num">{r.avg_move_ms.toFixed(1)}</td>
                    <td>
                      <div className="row tight">
                        {r.id ? (
                          <Link to={`/bots/${r.id}`}>{r.bot}</Link>
                        ) : (
                          <span>{r.bot}</span>
                        )}
                        {r.provisional && <Pill tone="warn">{t('ladder.provisional')}</Pill>}
                        {r.official && <Pill tone="accent">official</Pill>}
                      </div>
                    </td>
                    <td className="tag">{r.author ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <div className="grid two" style={{ marginTop: 18 }}>
        <Panel title={lang === 'zh' ? '评分方法' : 'Rating method'}>
          <p style={{ fontSize: '0.88rem' }}>{t('ladder.eloNote')}</p>
          <Note>
            {lang === 'zh'
              ? '平局记 0.5 分。违规（超时、崩溃、非法落子）直接判负，永远不能折算成胜利——这是防止机器人故意失败刷分的核心规则。'
              : 'A draw scores 0.5. A violation (timeout, crash, illegal move) is an immediate loss and can never be converted into a win — this is the core rule that prevents farming rating by failing on purpose.'}
          </Note>
          <p style={{ fontSize: '0.88rem', marginBottom: 0 }}>
            {lang === 'zh'
              ? 'Glicko-2 与 Bradley–Terry 作为分析工具并列展示，标准排名仍以 Elo 为准。'
              : 'Glicko-2 is reported alongside as an analysis tool; the standard ladder remains Elo.'}
          </p>
        </Panel>
        <Panel title={lang === 'zh' ? '样本与置信度' : 'Sample size and confidence'}>
          <p style={{ fontSize: '0.88rem' }}>
            {lang === 'zh'
              ? '对局数少于 20 的机器人标记为“样本不足”。在 20 局以内，Elo 的标准误差通常超过 ±80 分，名次差异不应被当作实力差异。'
              : 'Bots with fewer than 20 games are flagged provisional. Below 20 games the standard error of an Elo estimate usually exceeds ±80 points, so rank differences should not be read as strength differences.'}
          </p>
          <p style={{ fontSize: '0.88rem', marginBottom: 0 }}>
            {lang === 'zh'
              ? '不同棋盘尺寸、规则版本与时间预算各自独立排名，从不混合。'
              : 'Board sizes, ruleset versions and time budgets each have their own ladder and are never mixed.'}
          </p>
        </Panel>
      </div>
    </>
  )
}
