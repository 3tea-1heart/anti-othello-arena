import React, { useMemo } from 'react'

const PALETTE = ['var(--accent)', 'var(--warn)', 'var(--danger)', 'var(--ink-soft)', 'var(--muted)']

export interface Series {
  name: string
  points: Array<number | null>
  color?: string
  dashed?: boolean
}

export function LineChart({
  series,
  height = 220,
  yMin,
  yMax,
  xLabel,
  yLabel,
  markers,
  formatY = (v: number) => String(Math.round(v)),
}: {
  series: Series[]
  height?: number
  yMin?: number
  yMax?: number
  xLabel?: string
  yLabel?: string
  markers?: number[]
  formatY?: (v: number) => string
}) {
  const W = 680
  const H = height
  const padL = 42
  const padR = 14
  const padT = 12
  const padB = 26

  const n = Math.max(...series.map((s) => s.points.length), 2)
  const values = series.flatMap((s) => s.points.filter((p): p is number => p !== null))
  const lo = yMin ?? Math.min(0, ...values)
  const hi = yMax ?? Math.max(1, ...values)
  const span = hi - lo || 1

  const x = (i: number) => padL + (i / Math.max(1, n - 1)) * (W - padL - padR)
  const y = (v: number) => padT + (1 - (v - lo) / span) * (H - padT - padB)

  const ticks = 4
  const tickVals = Array.from({ length: ticks + 1 }, (_, i) => lo + (span * i) / ticks)

  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img">
      {tickVals.map((v, i) => (
        <g key={i}>
          <line className="gridline" x1={padL} x2={W - padR} y1={y(v)} y2={y(v)} />
          <text x={padL - 6} y={y(v) + 3} textAnchor="end">
            {formatY(v)}
          </text>
        </g>
      ))}
      <line className="axis" x1={padL} x2={W - padR} y1={H - padB} y2={H - padB} />
      <line className="axis" x1={padL} x2={padL} y1={padT} y2={H - padB} />
      {markers?.map((m, i) => (
        <line key={i} className="gridline" x1={x(m)} x2={x(m)} y1={padT} y2={H - padB} style={{ strokeDasharray: '3 3' }} />
      ))}
      {series.map((s, si) => {
        const color = s.color ?? PALETTE[si % PALETTE.length]
        let d = ''
        let pen = false
        const isolated: Array<[number, number]> = []
        s.points.forEach((p, i) => {
          if (p === null || Number.isNaN(p)) { pen = false; return }
          d += `${pen ? 'L' : 'M'}${x(i).toFixed(2)},${y(p).toFixed(2)}`
          if (!pen) isolated.push([x(i), y(p)])
          pen = true
        })
        return (
          <g key={si}>
            <path
              className="series"
              d={d}
              stroke={color}
              style={s.dashed ? { strokeDasharray: '4 3' } : undefined}
            />
            {isolated.map(([cx, cy], k) => (
              <circle key={k} cx={cx} cy={cy} r={3} fill={color} />
            ))}
          </g>
        )
      })}
      {xLabel && <text x={W - padR} y={H - 6} textAnchor="end">{xLabel}</text>}
      {yLabel && <text x={padL} y={padT - 2} textAnchor="start">{yLabel}</text>}
    </svg>
  )
}

export function Legend({ series }: { series: Series[] }) {
  return (
    <div className="legend">
      {series.map((s, i) => (
        <span key={s.name}>
          <i style={{ background: s.color ?? PALETTE[i % PALETTE.length] }} />
          {s.name}
        </span>
      ))}
    </div>
  )
}

/** Sequential colour ramp anchored on the theme accent. */
function ramp(t: number): string {
  const clamped = Math.max(0, Math.min(1, t))
  return `color-mix(in srgb, var(--accent) ${Math.round(8 + clamped * 82)}%, transparent)`
}

type HeatCell = { row: number; col: number; count: number; share: number; win_rate: number | null }

export function Heatmap({
  cells,
  size,
  valueOf,
  labelOf,
}: {
  cells: HeatCell[]
  size: number
  valueOf?: (c: HeatCell) => number
  labelOf?: (c: HeatCell) => string
}) {
  const max = useMemo(() => Math.max(...cells.map((c) => c.count), 1), [cells])
  return (
    <div>
      <div
        className="heat"
        style={{ gridTemplateColumns: `repeat(${size}, 1fr)`, maxWidth: 360 }}
      >
        {cells.map((c) => {
          const raw = valueOf ? valueOf(c) : c.count / max
          const unavailable = valueOf !== undefined && (c.win_rate === null || c.count === 0)
          return (
            <div
              key={`${c.row}-${c.col}`}
              style={{
                background: unavailable ? 'var(--surface-2)' : ramp(raw),
                outline: unavailable ? '1px dashed var(--line)' : undefined,
                outlineOffset: unavailable ? '-3px' : undefined,
              }}
              title={labelOf ? labelOf(c) : `${c.count} moves (${(c.share * 100).toFixed(2)}%)`}
            />
          )
        })}
      </div>
      <div className="legend" style={{ marginTop: 8 }}>
        <span>low</span>
        <span style={{ display: 'inline-flex', gap: 2 }}>
          {[0, 0.25, 0.5, 0.75, 1].map((t) => (
            <i key={t} style={{ background: ramp(t), width: 18, height: 8 }} />
          ))}
        </span>
        <span>high</span>
      </div>
    </div>
  )
}

export function ShareBars({
  parts,
}: {
  parts: Array<{ label: string; value: number; color: string }>
}) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1
  return (
    <div>
      <div style={{ display: 'flex', height: 18, border: '1px solid var(--line)', borderRadius: 2, overflow: 'hidden' }}>
        {parts.map((p) => (
          <div
            key={p.label}
            style={{ width: `${(p.value / total) * 100}%`, background: p.color, opacity: 0.8 }}
            title={`${p.label}: ${(p.value * 100).toFixed(1)}%`}
          />
        ))}
      </div>
      <div className="row" style={{ gap: 18, marginTop: 8, fontFamily: 'var(--mono)', fontSize: '0.8rem' }}>
        {parts.map((p) => (
          <span key={p.label}>
            <i style={{ display: 'inline-block', width: 8, height: 8, background: p.color, marginRight: 5, opacity: 0.8 }} />
            {p.label} {(p.value * 100).toFixed(1)}%
          </span>
        ))}
      </div>
    </div>
  )
}

export function Sparkbars({ values, height = 26 }: { values: number[]; height?: number }) {
  if (!values.length) return null
  const w = 6
  const gap = 2
  const W = values.length * (w + gap)
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${height}`} style={{ width: W, height }} aria-hidden>
      {values.map((v, i) => {
        const h = Math.max(2, Math.abs(v) * (height - 4))
        const color = v > 0 ? 'var(--accent)' : v < 0 ? 'var(--danger)' : 'var(--line-strong)'
        const yy = v > 0 ? (height - 2) / 2 - h / 2 : (height - 2) / 2 + h / 2 - h
        return <rect key={i} x={i * (w + gap)} y={yy} width={w} height={h} fill={color} opacity={0.75} />
      })}
    </svg>
  )
}
